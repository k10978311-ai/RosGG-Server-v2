"""Measured ping for the in-match HUD (the "200ms" indicator).

Evidence (client scripts decoded 2026-11-30, entity defs in extract/entities_out):
- ``Avatar.onRecvServerPing()`` is a client method; the client answers it at once with the exposed
  cell method ``onRecvClientPing()`` (Avatar.py names: 'cell', 'onRecvClientPing').
- ``iGMAdmin.onHeartbeatUpdate(INT32 ping)`` stores ``Globals.currentHeartbeatPing`` and calls
  ``UIBattlegroundsInGame.refreshPing``, which shows ``'%dms'``. The FLOAT overload is a cell method
  on iAntiCheating, not this client method.
The HUD keeps the literal placeholder "200ms" until this module overwrites it. It pings every
PING_EVERY seconds, times the reply and reports the round trip as a whole number of milliseconds.

Client indices (LOBBY_FINDINGS 2026-11-30 (7)): ``onRecvServerPing`` is raw 602 + 2 = 604 and
``onHeartbeatUpdate`` is raw 444 + 2 = 446. Run t6 used the default +3, so the client treated the
ping as ``onRecoverHP`` and never called ``onRecvClientPing``. On by default; ``BATTLE_PING=off``
disables it. The corrected round trip is not yet confirmed on a device.
"""

from __future__ import annotations

import os

import battle.wire as bf
from battle import requests as reqs

AVATAR_ID = bf.AVATAR_ID
PING_EVERY = float(os.environ.get("BATTLE_PING_EVERY", "2.0"))
REPLY_METHOD = "onRecvClientPing"


def ping_body():
    return bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onRecvServerPing")


def heartbeat_body(ms):
    return bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onHeartbeatUpdate", bf.i32(int(round(ms))))


class LatencyModule:
    def __init__(self, session):
        self.session = session
        self.sent_at = None
        self.last_ms = None

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_reply, self._on_reply)
        self.session.latency_module = self
        self.session.schedule(PING_EVERY, self._tick)

    def _tick(self):
        if self.session.closed:
            return
        if not getattr(self.session, "client_ready", True):     # loading screen: no entity calls yet
            self.session.schedule(PING_EVERY, self._tick)
            return
        self.sent_at = self.session._now()
        self.session.enqueue(ping_body())
        self.session.schedule(PING_EVERY, self._tick)

    def _is_reply(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"")
        return call is not None and call.method == REPLY_METHOD

    def _on_reply(self, msgid, payload):
        if self.sent_at is None:
            return b""
        ms = max(1.0, (self.session._now() - self.sent_at) * 1000.0)
        self.sent_at = None
        self.last_ms = ms
        self.replies = getattr(self, "replies", 0) + 1
        if self.replies == 1 or self.replies % 15 == 0:
            self.session._log("      [BATTLE] latency: onRecvClientPing #%d rtt %.0f ms -> onHeartbeatUpdate" % (self.replies, ms))
        return heartbeat_body(ms)


def enabled():
    return os.environ.get("BATTLE_PING", "on") == "on"


def register(session):
    if not enabled():
        return None
    mod = LatencyModule(session)
    mod.start()
    return mod

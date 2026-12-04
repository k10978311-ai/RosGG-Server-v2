"""Big-map marker pin (BattleGroundAvatar ``markPos``).

Evidence (client scripts decoded 2026-11-30): ``UIDtsMap.clickMapCoroutine`` / ``markSelfPositionOnMap`` /
``onRemoveMarkBtnEvent`` call ``cell.markPos(VECTOR2)`` (exposed, entities_out 099). The player's own pin is
drawn from the avatar property ``ownMarkPos`` (VECTOR2, OWN_CLIENT), which the gateway never set: the pin
stayed at its default (0, 0), the old warm-up spot near Training Base (LDPlayer 2026-11-30). This module
stores the pin for the match and sets ``ownMarkPos``. ``iBattleGround.onTeammateUpdateMarkPosition`` is the
teammates' pin (and team chat line); a solo player has none. The client treats inf / nan as "no marker".
"""

from __future__ import annotations

import math
import struct

import battle.wire as bf
from battle import requests as reqs

AVATAR_ID = bf.AVATAR_ID
MARK_METHOD = "markPos"


def mark_reply(x, z):
    """ownMarkPos property update for the player's own pin."""
    return bf.update_property("BattleGroundAvatar", "ownMarkPos", bf.vec2(float(x), float(z)))


def teammate_mark(entity_id, x, z):
    """onTeammateUpdateMarkPosition(entityID, pos): a teammate's pin (team play)."""
    return bf.entity_method(
        AVATAR_ID, "BattleGroundAvatar", "onTeammateUpdateMarkPosition",
        bf.i32(int(entity_id)) + bf.vec2(float(x), float(z)),
    )


class MarkerModule:
    def __init__(self, session):
        self.session = session
        self.position = None          # (x, z) or None when cleared

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_mark, self._on_mark)
        self.session.marker_module = self
        self.session._log("      [BATTLE] marker module started")

    def _is_mark(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"")
        return call is not None and call.method == MARK_METHOD

    def _on_mark(self, msgid, payload):
        call = reqs.decode(int(msgid), payload or b"")
        if call is None or len(call.args or b"") < 8:
            return b""
        x, z = struct.unpack_from("<2f", call.args, 0)
        cleared = any(math.isinf(v) or math.isnan(v) for v in (x, z))
        self.position = None if cleared else (float(x), float(z))
        self.session._log(
            "      [BATTLE] markPos %s" % ("cleared" if cleared else "(%.0f, %.0f)" % (x, z))
        )
        return mark_reply(x, z)


def register(session):
    mod = MarkerModule(session)
    mod.start()
    return mod

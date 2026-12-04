"""Fall damage from the client's landing report (BattleGroundAvatar.onGetFallDamage FLOAT).

What the FLOAT is (evidence, logs/server.prev6.log, 5 ordinary jumps on LDPlayer): the client sends
``jumpEnd(FLOAT)`` and ``onGetFallDamage(FLOAT)`` together after every landing, both with the SAME
value (89.0, 97.9, 99.2, 107.4, 107.9). docs/AIRCRAFT_PROTOCOL_MAPPING.md names it ``jumpEnd(speed)``.
So the FLOAT is the landing speed, not an HP amount. Applying it as damage (the old code, capped at
80) cost 80 HP on every ordinary jump and on the first touchdown after the loading screen.

Rule (gateway-authored; the original server's curve is not known):

- speed <= ``FALL_SAFE_SPEED`` (130, above the fastest ordinary jump measured, 107.9): no damage.
- above it: ``(speed - FALL_SAFE_SPEED) * FALL_DAMAGE_PER_SPEED`` HP, capped at ``FALL_DAMAGE_MAX``.
- no damage before the match flow reaches ``ground`` (waiting island, plane, parachute), and none
  within ``FALL_LAND_GRACE`` seconds of landing (the parachute touchdown report).

``FALL_DAMAGE_MODE=amount`` restores the old reading (FLOAT = HP, capped).

Applies HP loss through PlayerRuntimeState / zone mirror and routes fatal hits to
``results.notify_fatal_if_dead``.
"""

from __future__ import annotations

import os
import struct

import battle.wire as bf
from battle import requests as reqs
from battle.combat.heal import sync_player_health_messages
from battle.results.end_match import notify_fatal_if_dead

FALL_METHODS = frozenset({"onGetFallDamage"})
MAX_HIT = float(os.environ.get("FALL_DAMAGE_MAX", "80"))
SAFE_SPEED = float(os.environ.get("FALL_SAFE_SPEED", "130"))
DAMAGE_PER_SPEED = float(os.environ.get("FALL_DAMAGE_PER_SPEED", "1.0"))
LAND_GRACE = float(os.environ.get("FALL_LAND_GRACE", "3.0"))


def _parse_amount(args: bytes) -> float:
    data = bytes(args or b"")
    if len(data) < 4:
        return 0.0
    return float(struct.unpack_from("<f", data, 0)[0])


def damage_for_speed(speed: float, *, mode: str | None = None) -> float:
    """HP lost for one landing report (see the module docstring)."""
    raw = abs(float(speed))
    if raw != raw:          # NaN from a bad report
        return 0.0
    mode = (mode or os.environ.get("FALL_DAMAGE_MODE", "speed")).strip().lower()
    if mode == "amount":
        return min(MAX_HIT, raw) if raw > 0 else 0.0
    if raw <= SAFE_SPEED:
        return 0.0
    return min(MAX_HIT, (raw - SAFE_SPEED) * DAMAGE_PER_SPEED)


class FallDamageModule:
    def __init__(self, session):
        self.session = session

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_fall, self._on_fall)
        self.session.fall_damage_module = self
        self.session._log("      [BATTLE] fall_damage module started")

    def _is_fall(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        return call is not None and call.method in FALL_METHODS

    def _skip_reason(self) -> str:
        """Why a landing report cannot hurt now, or "" when it can."""
        flow = getattr(self.session, "flow", None)
        if flow is None:
            return ""
        if not flow.reached("ground"):
            return "stage %s" % (flow.stage or "none")
        landed = getattr(flow, "landed_at", None)
        if landed is not None and flow.now() - float(landed) < LAND_GRACE:
            return "parachute touchdown"
        return ""

    def _on_fall(self, msgid, payload):
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        if call is None or call.method not in FALL_METHODS:
            return b""
        raw = abs(_parse_amount(call.args))
        skip = self._skip_reason()
        amount = 0.0 if skip else damage_for_speed(raw)
        if amount <= 0:
            self.session._log(
                "      [BATTLE] fall_damage none speed=%.1f (%s)"
                % (raw, skip or "safe <= %.0f" % SAFE_SPEED)
            )
            return b""
        player = getattr(self.session, "player", None)
        zone = getattr(self.session, "zone_module", None)
        if player is not None:
            before = float(player.health)
            dealt = float(player.apply_damage(amount))
            after = float(player.health)
        elif zone is not None:
            before = float(zone.player_hp)
            after = max(0.0, before - amount)
            zone.player_hp = int(after)
            dealt = before - after
        else:
            return b""
        bodies = sync_player_health_messages(self.session, after, delta=0.0)
        for body in bodies:
            self.session.enqueue(body)
        flow = getattr(self.session, "flow", None)
        if flow is not None and dealt > 0:
            flow.add_damage(taken=dealt)
        notify_fatal_if_dead(self.session, reason="fall")
        self.session._log(
            "      [BATTLE] fall_damage speed=%.1f applied=%.1f hp=%.0f->%.0f"
            % (raw, dealt, before, after)
        )
        return b""


def register(session):
    mod = FallDamageModule(session)
    mod.start()
    return mod

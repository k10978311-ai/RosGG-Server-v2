"""Consumable usage, timed recovery cast (prop sing), and boost HP regen.

Handles BattleGroundAvatar BaseMethods:
- ``onStartPropSing(INT32 propID, INT32 count)`` (0xFD 0x86)
- ``cancelPropSing()`` (0xFD 0x8B)
- ``useProp(INT32 propID, INT32 count, STRING extra)`` (0xFD 0x84)

And CellMethods:
- ``startHeal()``, ``stopHeal()``
- ``startBattleRecoverSing(INT32 propID)``, ``cancelBattleRecoverSing()``

One cast uses one item (lane 4, 11.04-11.08). The server timer (``ConsumableSpec.duration``) ends
the cast. A ``useProp`` for the prop being cast is the client's own end of the same cast: it
finishes the cast once if at least ``duration - HEAL_EARLY_TOLERANCE`` has passed, is ignored when
it comes earlier (the timer still finishes it), and is ignored as a duplicate when it comes within
``HEAL_DUP_WINDOW`` seconds after the timer already finished that prop. Before this, a cast plus
its ``useProp`` used two items and healed twice. A ``useProp`` with no cast at all still uses the
item at once. ``onStartBattleRecoverSing`` / ``onFinishBattleRecover`` are ``iBattleReborn``
client methods, so a cancel sends ``onFinishBattleRecover`` only for a cast that was announced
with ``onStartBattleRecoverSing``.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass

import battle.wire as bf
from battle import requests as reqs
import battle.inventory.items as items_mod

AVATAR_ID = bf.AVATAR_ID
BOOST_TICK_SECONDS = 2.0
EARLY_TOLERANCE = float(os.environ.get("HEAL_EARLY_TOLERANCE", "0.5"))
DUP_WINDOW = float(os.environ.get("HEAL_DUP_WINDOW", "2.0"))

BASE_HEAL_METHODS = frozenset({"onStartPropSing", "cancelPropSing", "useProp"})
CELL_HEAL_METHODS = frozenset({
    "startHeal",
    "stopHeal",
    "startBattleRecoverSing",
    "cancelBattleRecoverSing",
    "requestReborn",
})


@dataclass(frozen=True)
class ConsumableSpec:
    """Stats for one consumable heal / energy / fuel item."""

    prop_id: int
    duration: float
    heal: float
    cap: float
    boost: float = 0.0
    speed_buff: float = 0.0


CONSUMABLES: dict[int, ConsumableSpec] = {
    # Bandages (4s cast, heals up to 75)
    101: ConsumableSpec(101, 4.0, 10.0, 75.0),
    117: ConsumableSpec(117, 4.0, 20.0, 75.0),
    # Med Kit (6s cast, +75 up to 75 per classic RoS)
    102: ConsumableSpec(102, 6.0, 75.0, 75.0),
    2504: ConsumableSpec(2504, 6.0, 75.0, 75.0),
    # First Aid / Super Aid (8s cast, full 100 heal)
    103: ConsumableSpec(103, 8.0, 100.0, 100.0),
    104: ConsumableSpec(104, 8.0, 100.0, 100.0),
    120: ConsumableSpec(120, 8.0, 100.0, 100.0),
    # Sports Drinks (4s cast, boost energy + speed)
    105: ConsumableSpec(105, 4.0, 0.0, 100.0, boost=35.0, speed_buff=1.02),
    115: ConsumableSpec(115, 4.0, 0.0, 100.0, boost=35.0, speed_buff=1.02),
    107: ConsumableSpec(107, 4.0, 0.0, 100.0, boost=60.0, speed_buff=1.06),
    119: ConsumableSpec(119, 4.0, 0.0, 100.0, boost=60.0, speed_buff=1.06),
    # Cardio Tonic / Painkillers / Super Serum (6s cast, boost energy + speed)
    106: ConsumableSpec(106, 6.0, 0.0, 100.0, boost=60.0, speed_buff=1.06),
    108: ConsumableSpec(108, 6.0, 0.0, 100.0, boost=60.0, speed_buff=1.06),
    121: ConsumableSpec(121, 6.0, 0.0, 100.0, boost=100.0, speed_buff=1.08),
}


def sync_player_health_messages(session, new_hp: float, delta: float = 0.0) -> list[bytes]:
    """Update PlayerRuntimeState + ZoneModule + client HP properties."""
    player = getattr(session, "player", None)
    zone = getattr(session, "zone_module", None)
    max_hp = float(getattr(player, "max_health", getattr(zone, "_player_hp", 100)) or 100)
    clamped = max(0.0, min(max_hp, float(new_hp)))
    if player is not None:
        player.health = clamped
        if clamped <= 0:
            player.set_eliminated()
    elif zone is not None:
        zone._player_hp = int(round(clamped))
    hp_int = int(round(clamped))
    if clamped <= 0:
        try:
            from battle.results.end_match import notify_fatal_if_dead

            notify_fatal_if_dead(session, reason="hp")
        except Exception:
            pass
    bodies = [
        bf.update_property("BattleGroundAvatar", "hp", bf.i32(hp_int)),
        bf.update_property("BattleGroundAvatar", "actualHP", bf.i32(hp_int)),
    ]
    if delta > 0.0:
        bodies.append(
            bf.entity_method(
                AVATAR_ID,
                "BattleGroundAvatar",
                "onRecoverHP",
                struct.pack("<ifi", hp_int, float(delta), AVATAR_ID),
            )
        )
        bodies.append(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onHealed"))
    return bodies


class HealModule:
    """Owns consumable cast timers, item deduction, HP recovery, and boost ticks."""

    def __init__(self, session):
        self.session = session
        self._sing_seq = 0
        self._active_token = 0
        self._active_prop = 0
        self._active_count = 1
        self._active_started = 0.0
        self._active_notify = False
        self._last_done = (0, -1e9)        # (prop_id, time) of the last cast the timer finished
        self.boost = 0.0
        self._boost_running = False

    def _now(self) -> float:
        now = getattr(self.session, "_now", None)
        if callable(now):
            return float(now())
        import time

        return time.monotonic()

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_heal_call, self._on_heal_call)
        self.session.heal_module = self
        self.session._log("      [BATTLE] heal module started")

    def _package(self):
        return getattr(self.session, "match_package", None)

    def _current_hp(self) -> tuple[float, float, bool]:
        player = getattr(self.session, "player", None)
        zone = getattr(self.session, "zone_module", None)
        if player is not None:
            return float(player.health), float(player.max_health or 100.0), bool(player.alive)
        if zone is not None:
            return float(getattr(zone, "player_hp", 100)), 100.0, True
        return 100.0, 100.0, True

    def _decode(self, msgid, payload):
        m = int(msgid)
        if reqs.BASE_MSGID_MIN <= m <= reqs.BASE_MSGID_MAX:
            call = reqs.decode_base(m, payload or b"", log=self.session._log)
            if call is not None and call.method in BASE_HEAL_METHODS:
                return call
        elif reqs.MSGID_MIN <= m <= reqs.MSGID_MAX:
            call = reqs.decode(m, payload or b"", log=self.session._log)
            if call is not None and call.entity == "BattleGroundAvatar" and call.method in CELL_HEAL_METHODS:
                return call
        return None

    def _is_heal_call(self, msgid, payload) -> bool:
        return self._decode(msgid, payload) is not None

    def is_singing(self) -> bool:
        return self._active_token != 0

    def cancel_sing(self, reason: str = "cancel") -> None:
        if self._active_token == 0:
            return
        old_prop = self._active_prop
        notify = self._active_notify
        self._active_token = 0
        self._active_prop = 0
        self._active_count = 1
        self._active_notify = False
        player = getattr(self.session, "player", None)
        if player is not None and player.action_state == "healing":
            player.action_state = "idle"
        if notify:
            self.session.enqueue(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onFinishBattleRecover"))
        self.session._log("      [BATTLE] heal cancelled prop=%s (%s)" % (old_prop, reason))

    def _on_heal_call(self, msgid, payload) -> bytes:
        call = self._decode(msgid, payload)
        if call is None:
            return b""
        method = call.method
        if method in ("cancelPropSing", "stopHeal", "cancelBattleRecoverSing"):
            self.cancel_sing(method)
            return b""
        if method in ("onStartPropSing", "startBattleRecoverSing"):
            prop_id, count = self._parse_prop_count(call.args, default_prop=101)
            self._begin_sing(prop_id, count, notify_client=(method == "startBattleRecoverSing"))
            return b""
        if method == "startHeal":
            prop_id = self._pick_default_heal()
            if prop_id > 0:
                self._begin_sing(prop_id, 1, notify_client=True)
            return b""
        if method == "useProp":
            prop_id, count = self._parse_prop_count(call.args, default_prop=0)
            self._on_use_prop(prop_id, count)
            return b""
        if method == "requestReborn":
            self._on_reborn(call.args)
            return b""
        return b""

    def _on_reborn(self, args: bytes) -> None:
        """requestReborn(BOOL). True stands a downed player back up. False leaves the bleed running."""
        accept = True if not args else args[0] != 0
        player = getattr(self.session, "player", None)
        if player is None or not accept or not getattr(player, "downed", False):
            self.session._log("      [BATTLE] reborn ignored")
            return
        from battle.combat.fire import clear_downed

        clear_downed(self.session, health=max(30.0, float(player.health)))

    def _on_use_prop(self, prop_id: int, count: int) -> None:
        """Client-side end of a cast (or an instant use with no cast). See the module docstring."""
        now = self._now()
        if self._active_token and self._active_prop == int(prop_id):
            spec = CONSUMABLES.get(int(prop_id))
            need = max(0.0, float(spec.duration) - EARLY_TOLERANCE) if spec else 0.0
            elapsed = now - self._active_started
            if elapsed + 1e-9 < need:
                self.session._log(
                    "      [BATTLE] heal useProp early prop=%s after %.1fs of %.1fs (server timer finishes)"
                    % (prop_id, elapsed, spec.duration if spec else 0.0)
                )
                return
            self._complete_active("useProp")
            return
        last_prop, last_at = self._last_done
        if last_prop == int(prop_id) and now - last_at <= DUP_WINDOW:
            self.session._log("      [BATTLE] heal useProp duplicate prop=%s (cast already finished)" % prop_id)
            return
        self._finish_use(prop_id, count)

    def _complete_active(self, reason: str) -> None:
        prop_id = self._active_prop
        count = self._active_count
        self._active_token = 0
        self._active_prop = 0
        self._active_notify = False
        player = getattr(self.session, "player", None)
        if player is not None and player.action_state == "healing":
            player.action_state = "idle"
        self._last_done = (int(prop_id), self._now())
        self.session._log("      [BATTLE] heal cast done prop=%s (%s)" % (prop_id, reason))
        self._finish_use(prop_id, count)

    def _parse_prop_count(self, args: bytes, default_prop: int = 0) -> tuple[int, int]:
        r = reqs.ArgReader(args)
        prop_id = r.i32() if r.remaining() >= 4 else default_prop
        count = r.i32() if r.remaining() >= 4 else 1
        return int(prop_id), max(1, int(count))

    def _pick_default_heal(self) -> int:
        pkg = self._package()
        if pkg is None:
            return 0
        for pid in (103, 102, 101, 105, 108):
            if int(pkg.folded.get(pid, 0)) > 0:
                return pid
        return 0

    def _can_use_spec(self, spec: ConsumableSpec) -> bool:
        cur_hp, max_hp, alive = self._current_hp()
        if not alive:
            return False
        pkg = self._package()
        if pkg is None or int(pkg.folded.get(spec.prop_id, 0)) <= 0:
            return False
        if spec.boost > 0.0:
            return self.boost < 100.0 or cur_hp < max_hp
        return cur_hp < spec.cap

    def _begin_sing(self, prop_id: int, count: int, *, notify_client: bool = False) -> None:
        spec = CONSUMABLES.get(int(prop_id))
        if spec is None:
            self.session._log("      [BATTLE] heal ignore unsupported prop=%s" % prop_id)
            return
        if not self._can_use_spec(spec):
            cur_hp, _m, _a = self._current_hp()
            self.session._log("      [BATTLE] heal reject prop=%s hp=%.0f" % (prop_id, cur_hp))
            return
        self.cancel_sing("replace")
        self._sing_seq += 1
        token = self._sing_seq
        self._active_token = token
        self._active_prop = int(prop_id)
        self._active_count = 1
        self._active_started = self._now()
        self._active_notify = bool(notify_client)
        player = getattr(self.session, "player", None)
        if player is not None:
            player.action_state = "healing"
        if notify_client:
            self.session.enqueue(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onStartBattleRecoverSing"))
        self.session.schedule(float(spec.duration), self._on_sing_timer, token)
        self.session._log("      [BATTLE] heal start sing prop=%s duration=%.1fs" % (prop_id, spec.duration))

    def _on_sing_timer(self, token: int) -> None:
        if self.session.closed or token != self._active_token:
            return
        self._complete_active("timer")

    def _finish_use(self, prop_id: int, count: int = 1) -> None:
        spec = CONSUMABLES.get(int(prop_id))
        if spec is None:
            return
        pkg = self._package()
        cur_hp, max_hp, alive = self._current_hp()
        if not alive or pkg is None or int(pkg.folded.get(spec.prop_id, 0)) <= 0:
            return
        if spec.boost <= 0.0 and cur_hp >= spec.cap:
            return

        taken, del_bodies = items_mod.deduct_bag_item(self.session, pkg, spec.prop_id, 1)
        if taken <= 0:
            return
        bodies: list[bytes] = list(del_bodies)
        bodies.append(
            bf.entity_method(
                AVATAR_ID,
                "BattleGroundAvatar",
                "onPropSingFinishServer",
                struct.pack("<ii", spec.prop_id, 1),
            )
        )

        new_hp = cur_hp
        if spec.heal > 0.0 and cur_hp < spec.cap:
            new_hp = min(spec.cap, max_hp, cur_hp + spec.heal)
        delta = max(0.0, new_hp - cur_hp)
        if delta > 0.0 or spec.heal > 0.0:
            bodies.extend(sync_player_health_messages(self.session, new_hp, delta=delta))
        player = getattr(self.session, "player", None)
        if player is not None and getattr(player, "downed", False) and spec.heal > 0.0:
            from battle.combat.fire import clear_downed

            clear_downed(self.session, health=new_hp)

        if spec.boost > 0.0:
            self.boost = min(100.0, self.boost + spec.boost)
            speed = spec.speed_buff if spec.speed_buff > 1.0 else (1.06 if self.boost >= 60.0 else 1.02)
            bodies.append(bf.update_property("BattleGroundAvatar", "boostSpeedBuff", bf.f32(speed)))
            if not self._boost_running:
                self._boost_running = True
                self.session.schedule(BOOST_TICK_SECONDS, self._boost_tick)

        for body in bodies:
            self.session.enqueue(body)
        self.session._log(
            "      [BATTLE] heal complete prop=%s hp=%.0f->%.0f boost=%.0f bag_left=%s"
            % (spec.prop_id, cur_hp, new_hp, self.boost, pkg.folded.get(spec.prop_id, 0))
        )

    def _boost_tick(self) -> None:
        if self.session.closed:
            self._boost_running = False
            return
        cur_hp, max_hp, alive = self._current_hp()
        if not alive or self.boost <= 0.0:
            self._boost_running = False
            self.session.enqueue(bf.update_property("BattleGroundAvatar", "boostSpeedBuff", bf.f32(1.0)))
            return
        regen = 3.0 if self.boost > 60.0 else (2.0 if self.boost > 20.0 else 1.0)
        self.boost = max(0.0, self.boost - 3.0)
        if cur_hp < max_hp:
            new_hp = min(max_hp, cur_hp + regen)
            delta = max(0.0, new_hp - cur_hp)
            for body in sync_player_health_messages(self.session, new_hp, delta=delta):
                self.session.enqueue(body)
        if self.boost <= 0.0:
            self._boost_running = False
            self.session.enqueue(bf.update_property("BattleGroundAvatar", "boostSpeedBuff", bf.f32(1.0)))
            return
        self.session.schedule(BOOST_TICK_SECONDS, self._boost_tick)


def register(session):
    mod = HealModule(session)
    mod.start()
    return mod

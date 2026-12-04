"""Server-side Solo bot decisions for the wire match.

Bots stay off the client while ``BOT_CLIENT_ENTITIES`` is off (a Robot
createEntity crashed the Android client). This module still moves their
``PlayerRuntimeState`` with the same zone, loot, weapon, heal and ammo tables
the human uses. It never writes a win by itself and never sets health to zero
except through ``apply_damage`` / ``apply_damage_to_human``.

Outgoing shots are sent only when bot entities are actually shown. An invisible
bot that can damage a player the player cannot aim at is not a fair fight.
They still loot, heal, walk out of the storm and die to it.

``solo_engine`` is not imported. That simulator is a different protocol.
"""

from __future__ import annotations

import math
import time

import battle.wire as bf
from battle.combat.fire import (
    _alive_bots,
    _sync_alive_num,
    apply_damage_to_human,
    damage_for_weapon,
)
from battle.player_entity import (
    ACTION_HEAL,
    ACTION_NONE,
    ACTION_RELOAD,
    LIFECYCLE_AIRCRAFT,
    LIFECYCLE_GROUND,
    LIFECYCLE_MATCH_LOADING,
    LIFECYCLE_PARACHUTE,
    LIFECYCLE_PREP,
    LIFECYCLE_VEHICLE,
    MOVEMENT_IDLE,
    MOVEMENT_SPRINT,
    MOVEMENT_WALK,
)

TICK_S = 0.5
BUDGET_S = 0.002
WALK_UNITS_PER_S = 60.0
SPRINT_UNITS_PER_S = 90.0
FALL_UNITS_PER_S = 45.0
GLIDE_UNITS_PER_S = 80.0
PICKUP_RANGE = 30.0
SEEK_RANGE = 800.0
SIGHT_RANGE = 1500.0
GROUND_Y = -677.0
HEAL_BELOW = 45.0
BAG_LIMIT = 60
_AIR_SAFE = frozenset({
    LIFECYCLE_MATCH_LOADING,
    LIFECYCLE_PREP,
    LIFECYCLE_AIRCRAFT,
    LIFECYCLE_PARACHUTE,
})


def attach(session):
    """Register stage listeners once. Does not send packets."""
    beh = getattr(session, "bot_behavior", None)
    if beh is None:
        beh = BotBehavior(session)
        session.bot_behavior = beh
    beh.hook()
    return beh


def _roster_size(session) -> int:
    mod = getattr(session, "bots_module", None)
    ids = list(getattr(mod, "bot_ids", []) or [])
    combatants = getattr(session, "combatants", None) or {}
    ever = [b for b in combatants.values() if getattr(b, "is_bot", False)]
    return max(len(ids), len(ever))


def maybe_last_standing(session, *, zone_closed=False) -> bool:
    """Win only when the human is alive and every bot is dead.

    A match that never spawned bots still ends on the final circle, which is
    the previous rule. Closing the circle does not erase living bots.
    """
    results = getattr(session, "results_module", None)
    if results is None or getattr(results, "ended", False) or session.closed:
        return False
    if getattr(session, "training", False):      # ROStopia practice has no winner
        return False
    player = getattr(session, "player", None)
    if player is None or not getattr(player, "alive", False):
        return False
    if _alive_bots(session):
        return False
    if _roster_size(session) <= 0 and not zone_closed:
        return False
    if hasattr(results, "declare_victory"):
        results.declare_victory(placement=1, kills=getattr(player, "kills", None))
        return True
    return False


def on_bot_died(session, bot, *, resolve=True) -> None:
    """Death crate, alive count, and last-standing check. No kill credit."""
    if bot is None:
        return
    from battle.loot.props import drop_combatant_loadout

    drop_combatant_loadout(session, bot)
    eid = getattr(bot, "entity_id", None)
    if eid:
        from battle.bots.controller import client_entities

        if client_entities():
            session.enqueue(bf.leave_aoi(int(eid)))
    player = getattr(session, "player", None)
    alive = len(_alive_bots(session))
    if player is not None and getattr(player, "alive", False):
        alive += 1
    _sync_alive_num(session, alive)
    if resolve:
        maybe_last_standing(session)


class BotBehavior:
    def __init__(self, session):
        self.session = session
        self._hooked = False
        self._running = False
        self._flight_started = False
        self._cursor = 0
        self.last_tick_s = 0.0
        self.last_processed = 0

    def hook(self):
        if self._hooked or self.session.closed:
            return
        self._hooked = True
        flow = getattr(self.session, "flow", None)
        if flow is not None and hasattr(flow, "on_enter"):
            flow.on_enter("aircraft", self._on_aircraft)
            flow.on_enter("parachute", self._on_parachute)
            flow.on_enter("ground", self._on_ground)
        else:
            self._ensure_tick()

    def _on_aircraft(self, _stage):
        self._start_flight()
        self._ensure_tick()

    def _on_parachute(self, _stage):
        self._begin_fall()
        self._ensure_tick()

    def _on_ground(self, _stage):
        self._ensure_tick()

    def _ensure_tick(self):
        if self._running or self.session.closed:
            return
        self._running = True
        self.session.schedule(TICK_S, self._tick)

    def _alive(self):
        return _alive_bots(self.session)

    def _start_flight(self):
        if self._flight_started or self.session.closed:
            return
        self._flight_started = True
        zone = getattr(self.session, "zone_module", None)
        center = getattr(zone, "_blue_center", (0.0, 0.0)) if zone is not None else (0.0, 0.0)
        radius = float(getattr(zone, "_blue_radius", 0.0) or 0.0) if zone is not None else 0.0
        if radius < 50.0:
            radius = 800.0
        durations = getattr(getattr(self.session, "timeline", None), "durations", {}) or {}
        dur = float(durations.get("boarding", 6.0)) + float(durations.get("flight", 85.0))
        height = float(bf.PLANE_HEIGHT) if hasattr(bf, "PLANE_HEIGHT") else 500.0
        cfg = getattr(getattr(self.session, "bots_module", None), "cfg", {}) or {}
        seed = int(cfg.get("seed", 69))
        import random

        rng = random.Random(seed)
        for bot in self._alive():
            ang = rng.random() * (2.0 * math.pi)
            rad = (rng.random() ** 0.5) * radius * 0.65
            dest = (float(center[0]) + math.cos(ang) * rad, height, float(center[1]) + math.sin(ang) * rad)
            bot._flight_from = tuple(bot.position)
            bot._flight_to = dest
            bot._flight_t = 0.0
            bot._flight_dur = max(1.0, dur)
            bot._phase = "flight"
            bot.lifecycle = LIFECYCLE_AIRCRAFT

    def _begin_fall(self):
        for bot in self._alive():
            if getattr(bot, "_phase", "") == "ground":
                continue
            if getattr(bot, "_flight_to", None) is None:
                x, _y, z = bot.position
                bot._flight_to = (x, GROUND_Y, z)
            bot._phase = "fall"
            bot.lifecycle = LIFECYCLE_PARACHUTE

    def _tick(self):
        if self.session.closed:
            self._running = False
            return
        flow = getattr(self.session, "flow", None)
        stage = getattr(flow, "stage", None)
        if stage in ("results", "lobby"):
            self._running = False
            return
        started = time.perf_counter()
        bots = self._alive()
        processed = 0
        if bots:
            n = len(bots)
            begin = self._cursor % n
            for i in range(n):
                if processed and (time.perf_counter() - started) >= BUDGET_S:
                    break
                bot = bots[(begin + i) % n]
                try:
                    self._step(bot, TICK_S)
                except Exception as exc:
                    self.session._log("      [BATTLE] bot step failed: %r" % (exc,))
                processed += 1
                results = getattr(self.session, "results_module", None)
                if results is not None and getattr(results, "ended", False):
                    break
            self._cursor = (begin + processed) % n
        elapsed = time.perf_counter() - started
        self.last_tick_s = elapsed
        self.last_processed = processed
        try:
            from analytics.collector import collect

            collect("bot.tick", ms=round(elapsed * 1000.0, 3), processed=processed, alive=len(bots))
        except Exception:
            pass
        if not self.session.closed and stage not in ("results", "lobby"):
            self.session.schedule(TICK_S, self._tick)
        else:
            self._running = False

    def _step(self, bot, dt):
        results = getattr(self.session, "results_module", None)
        if results is not None and getattr(results, "ended", False):
            return
        phase = getattr(bot, "_phase", "")
        if phase == "flight":
            self._flight_step(bot, dt)
            return
        if phase == "fall" or bot.lifecycle == LIFECYCLE_PARACHUTE:
            self._fall_step(bot, dt)
            return
        if phase != "ground":
            return
        now = self.session._now()
        if bot.action_state == ACTION_HEAL and now < float(getattr(bot, "_busy_until", 0.0) or 0.0):
            return
        if now >= float(getattr(bot, "_busy_until", 0.0) or 0.0) and bot.action_state in (ACTION_HEAL, ACTION_RELOAD):
            bot.action_state = ACTION_NONE
        if self._outside(bot):
            self._step_xz(bot, self._zone_center(), dt, SPRINT_UNITS_PER_S)
            bot.movement_state = MOVEMENT_SPRINT
            return
        self._maybe_reload(bot)
        seen = self._human_visible(bot)
        if seen is not None and self._try_shoot(bot, seen[0], seen[1]):
            bot.movement_state = MOVEMENT_WALK
            return
        if bot.health < HEAL_BELOW and (seen is None or seen[1] > 400.0):
            if self._try_heal(bot):
                return
        loot = self._nearest_useful(bot)
        if loot is not None:
            row = loot[1]
            if loot[0] <= PICKUP_RANGE:
                self._take(bot, loot[2], row)
            else:
                self._step_xz(bot, (row["x"], row["z"]), dt, WALK_UNITS_PER_S)
            bot.movement_state = MOVEMENT_WALK
            return
        self._patrol(bot, dt)

    def _flight_step(self, bot, dt):
        bot._flight_t = float(getattr(bot, "_flight_t", 0.0)) + dt
        dur = max(0.1, float(getattr(bot, "_flight_dur", 85.0)))
        k = min(1.0, bot._flight_t / dur)
        x0, y0, z0 = bot._flight_from
        x1, y1, z1 = bot._flight_to
        bot.sync_position(x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, z0 + (z1 - z0) * k)
        bot.lifecycle = LIFECYCLE_AIRCRAFT
        bot.movement_state = MOVEMENT_IDLE
        if k >= 1.0:
            bot._phase = "fall"
            bot.lifecycle = LIFECYCLE_PARACHUTE

    def _fall_step(self, bot, dt):
        dest = getattr(bot, "_flight_to", None) or bot.position
        self._step_xz(bot, (dest[0], dest[2]), dt, GLIDE_UNITS_PER_S)
        x, y, z = bot.position
        y = max(GROUND_Y, y - FALL_UNITS_PER_S * dt)
        bot.sync_position(x, y, z)
        bot.lifecycle = LIFECYCLE_PARACHUTE
        if y <= GROUND_Y + 0.05:
            bot.sync_position(x, GROUND_Y, z)
            bot._phase = "ground"
            bot.lifecycle = LIFECYCLE_GROUND
            bot.movement_state = MOVEMENT_IDLE
            bot.action_state = ACTION_NONE

    def _zone_center(self):
        zone = getattr(self.session, "zone_module", None)
        center = getattr(zone, "_blue_center", (0.0, 0.0)) if zone is not None else (0.0, 0.0)
        return float(center[0]), float(center[1])

    def _outside(self, bot) -> bool:
        zone = getattr(self.session, "zone_module", None)
        if zone is None or not getattr(zone, "_play_started", False):
            return False
        if bot.lifecycle in _AIR_SAFE:
            return False
        from battle.zone.safe_zone import in_blue_circle

        x, _y, z = bot.position
        return not in_blue_circle(x, z, zone._blue_center, zone._blue_radius)

    def _step_xz(self, bot, xz, dt, speed):
        x, y, z = bot.position
        dx = float(xz[0]) - x
        dz = float(xz[1]) - z
        dist = math.hypot(dx, dz)
        if dist < 1.0:
            return
        step = min(dist, float(speed) * float(dt))
        bot.sync_position(x + dx / dist * step, y, z + dz / dist * step)

    def _human_visible(self, bot):
        human = getattr(self.session, "player", None)
        if human is None or not getattr(human, "alive", False):
            return None
        if human.lifecycle not in (LIFECYCLE_GROUND, LIFECYCLE_VEHICLE):
            return None
        dist = _xz(bot.position, human.position)
        if dist is None or dist > SIGHT_RANGE:
            return None
        return human, dist

    def _gun(self, bot):
        for slot in (1, 2):
            wid = int((bot.gun_slots or {}).get(slot) or 0)
            mag = int((bot.mags or {}).get(str(slot), 0) or 0)
            if wid and mag > 0:
                return slot, wid, mag
        for slot in (1, 2):
            wid = int((bot.gun_slots or {}).get(slot) or 0)
            if wid:
                return slot, wid, 0
        return 0, 0, 0

    def _maybe_reload(self, bot):
        slot, wid, mag = self._gun(bot)
        if not wid or mag > 0:
            return
        ammo = bf.GUN_AMMO.get(int(wid))
        if not ammo:
            return
        have = int(bot.battle_inventory.get(str(ammo), 0) or 0)
        if have <= 0:
            return
        size = int(bf.gun_mag_size(wid))
        take = min(size, have)
        left = have - take
        if left > 0:
            bot.battle_inventory[str(ammo)] = left
        else:
            bot.battle_inventory.pop(str(ammo), None)
        bot.mags[str(slot)] = take
        bot.action_state = ACTION_RELOAD
        bot._busy_until = self.session._now() + 2.0

    def _try_shoot(self, bot, human, dist) -> bool:
        from battle.bots.controller import client_entities

        if not client_entities():
            return False
        if bot.action_state == ACTION_HEAL:
            return False
        if self.session._now() < float(getattr(bot, "_next_shot", 0.0) or 0.0):
            return False
        slot, wid, mag = self._gun(bot)
        if not wid or mag <= 0:
            return False
        if dist > float(bf.weapon_combat_spec(wid)[2]):
            return False
        raw = damage_for_weapon(wid, dist, headshot=False)
        if raw <= 0:
            return False
        bot.mags[str(slot)] = mag - 1
        bot._next_shot = self.session._now() + 0.45
        apply_damage_to_human(self.session, raw, reason="bot")
        bot.damage_dealt = float(getattr(bot, "damage_dealt", 0.0)) + raw
        return True

    def _try_heal(self, bot) -> bool:
        from battle.combat.heal import CONSUMABLES

        if bot.action_state == ACTION_HEAL:
            return False
        for pid, spec in CONSUMABLES.items():
            if spec.heal <= 0 or bot.health >= spec.cap:
                continue
            key = str(pid)
            have = int(bot.battle_inventory.get(key, 0) or 0)
            if have <= 0:
                continue
            if have == 1:
                bot.battle_inventory.pop(key, None)
            else:
                bot.battle_inventory[key] = have - 1
            bot.action_state = ACTION_HEAL
            bot._busy_until = self.session._now() + float(spec.duration)
            self.session.schedule(float(spec.duration), self._finish_heal, bot, float(spec.heal), float(spec.cap))
            return True
        return False

    def _finish_heal(self, bot, heal, cap):
        if self.session.closed or not getattr(bot, "alive", False):
            return
        if bot.health < cap:
            bot.health = min(float(bot.max_health), min(cap, bot.health + heal))
        if bot.action_state == ACTION_HEAL:
            bot.action_state = ACTION_NONE

    def _nearest_useful(self, bot):
        props = getattr(self.session, "props_module", None)
        rows = getattr(props, "props", None) or {}
        best = None
        for eid, row in rows.items():
            dist = _xz(bot.position, (row.get("x", 0.0), 0.0, row.get("z", 0.0)))
            if dist is None or dist > SEEK_RANGE:
                continue
            if not self._wants(bot, int(row.get("prop_id", 0) or 0)):
                continue
            if best is None or dist < best[0]:
                best = (dist, row, eid)
        return best

    def _wants(self, bot, prop_id: int) -> bool:
        if prop_id <= 0 or not bf.package_item_ok(prop_id):
            return False
        if prop_id in bf.GUN_MAG or prop_id in bf.GUN_AMMO:
            return not all(int((bot.gun_slots or {}).get(s) or 0) for s in (1, 2))
        if prop_id in set(bf.GUN_AMMO.values()):
            return _inv_count(bot) < BAG_LIMIT
        from battle.combat.heal import CONSUMABLES
        from battle.inventory.items import HELMET_STATS, VEST_STATS

        if prop_id in CONSUMABLES or prop_id in HELMET_STATS or prop_id in VEST_STATS:
            return _inv_count(bot) < BAG_LIMIT or prop_id in HELMET_STATS or prop_id in VEST_STATS
        return False

    def _take(self, bot, eid, row):
        props = getattr(self.session, "props_module", None)
        if props is None or eid not in props.props:
            return
        prop_id = int(row.get("prop_id", 0) or 0)
        amount = max(1, int(row.get("amount", 1) or 1))
        slots_open = not all(int((bot.gun_slots or {}).get(s) or 0) for s in (1, 2))
        if slots_open and (prop_id in bf.GUN_MAG or prop_id in bf.GUN_AMMO):
            slot = 1 if not int(bot.gun_slots.get(1) or 0) else 2
            bot.gun_slots[slot] = prop_id
            bot.mags[str(slot)] = int(bf.gun_mag_size(prop_id))
            ammo = bf.GUN_AMMO.get(prop_id)
            if ammo:
                key = str(ammo)
                bot.battle_inventory[key] = int(bot.battle_inventory.get(key, 0) or 0) + int(bf.GUN_AMMO_GRANT)
        else:
            from battle.inventory.items import HELMET_STATS, VEST_STATS

            if prop_id in HELMET_STATS:
                dur, red = HELMET_STATS[prop_id]
                bot.helmet = prop_id
                bot.helmet_durability = int(dur)
                bot.helmet_reduction = float(red)
            elif prop_id in VEST_STATS:
                dur, red = VEST_STATS[prop_id]
                bot.vest = prop_id
                bot.vest_durability = int(dur)
                bot.vest_reduction = float(red)
            else:
                if _inv_count(bot) >= BAG_LIMIT:
                    return
                key = str(prop_id)
                bot.battle_inventory[key] = int(bot.battle_inventory.get(key, 0) or 0) + amount
        props.props.pop(eid, None)
        self.session.enqueue(bf.leave_aoi(int(eid)))

    def _patrol(self, bot, dt):
        mark = getattr(bot, "_patrol", None)
        x, _y, z = bot.position
        if mark is not None and math.hypot(mark[0] - x, mark[1] - z) < 20.0:
            mark = None
        if mark is None:
            import random

            rng = random.Random(int(getattr(bot, "entity_id", 1) or 1) + int(self.session._now() * 10))
            cx, cz = self._zone_center()
            zone = getattr(self.session, "zone_module", None)
            radius = float(getattr(zone, "_blue_radius", 400.0) or 400.0) if zone is not None else 400.0
            radius = max(40.0, radius * 0.5)
            ang = rng.random() * (2.0 * math.pi)
            mark = (cx + math.cos(ang) * rng.random() * radius, cz + math.sin(ang) * rng.random() * radius)
            bot._patrol = mark
        self._step_xz(bot, mark, dt, WALK_UNITS_PER_S)
        bot.movement_state = MOVEMENT_WALK


def _xz(a, b):
    if not a or not b or len(a) < 3 or len(b) < 3:
        return None
    return math.hypot(float(a[0]) - float(b[0]), float(a[2]) - float(b[2]))


def _inv_count(bot) -> int:
    return sum(int(v or 0) for v in (bot.battle_inventory or {}).values())

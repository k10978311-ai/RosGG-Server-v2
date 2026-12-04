"""MatchSession combat: fire / shootHit → mag consume, bot HP, kills, victory.

Client reports ``fire``, ``shootHit``, ``shootNotHit`` (Avatar cell methods).
A hit deals ``battle.wire.weapon_combat_spec`` damage for the equipped gun.
Damage stays at the table base until ``falloff_start``, then falls linearly to
0 at ``max_range``. Past ``max_range`` it is 0.
No equipped gun, an empty magazine, or a target past max range deals 0. The old
flat ``COMBAT_BULLET_DAMAGE`` value is not used.

Robot visual ``damage``/``die`` S2C remains unverified (BOT_ENTITIES.md). The
server still tracks bot HP, aliveNum, and Solo victory when the human is the
last living combatant.

Armor mitigation uses MatchPackage helmet/vest reduction for the human and the
same fields on a bot when that bot has looted gear.
"""

from __future__ import annotations

import os
import struct

import battle.wire as bf
from battle import requests as reqs
from battle.results.end_match import notify_fatal_if_dead

FIRE_METHODS = frozenset({"fire", "shootHit", "shootNotHit", "chargeShootHit"})
HIT_METHODS = frozenset({"shootHit", "chargeShootHit"})
THROW_METHODS = frozenset({"onDtsWeaponBombPrepare", "onDtsWeaponBombThrow"})
DOWNED_BLEED_SECONDS = float(os.environ.get("BATTLE_DOWNED_SECS", "15"))
DOWNED_REASONS = frozenset({"combat", "bot", "grenade"})

# Shots use battle.wire.weapon_combat_spec. COMBAT_BULLET_DAMAGE is intentionally ignored.
HEADSHOT_MULT = float(os.environ.get("COMBAT_HEADSHOT_MULT", "2.0"))
# HIT_PART: 0 unknown, common head indices vary — treat 1 as head (proposed).
HEAD_PARTS = frozenset({1, 2})


def _mags(session) -> list:
    mags = getattr(session, "weapon_mags", None)
    if not isinstance(mags, list) or len(mags) < 12:
        mags = [0] * 12
        session.weapon_mags = mags
    return mags


def _current_slot(session) -> int:
    equip = getattr(session, "equip_module", None)
    if equip is not None and int(getattr(equip, "current_slot", 0) or 0) in (1, 2):
        return int(equip.current_slot)
    slot = int(getattr(session, "_equip_cur_slot", 0) or 0)
    return slot if slot in (1, 2) else 0


def equipped_weapon_id(session) -> int:
    """Gun id in the active slot, or 0 when the player is unarmed."""
    slot = _current_slot(session)
    if slot not in (1, 2):
        return 0
    player = getattr(session, "player", None)
    slots = getattr(player, "gun_slots", None) if player is not None else None
    if isinstance(slots, dict):
        return int(slots.get(slot) or 0)
    return 0


def xz_distance(a, b):
    """Horizontal distance, or None when either pose is missing."""
    if not a or not b or len(a) < 3 or len(b) < 3:
        return None
    dx = float(a[0]) - float(b[0])
    dz = float(a[2]) - float(b[2])
    return (dx * dx + dz * dz) ** 0.5


def damage_for_weapon(weapon_id, distance, *, headshot=False) -> float:
    """Damage from the verified weapon table. 0 with no gun or past max range."""
    wid = int(weapon_id or 0)
    if wid <= 0:
        return 0.0
    base, start, max_r, hs = bf.weapon_combat_spec(wid)
    dmg = float(base)
    if distance is not None:
        dist = float(distance)
        if dist > float(max_r):
            return 0.0
        if dist > float(start) and float(max_r) > float(start):
            t = (dist - float(start)) / (float(max_r) - float(start))
            dmg = float(base) * (1.0 - t)
    if headshot:
        dmg *= float(hs)
    return max(0.0, dmg)


def consume_magazine_round(session) -> list:
    """Spend one round from the active gun mag. Returns property sync bodies."""
    slot = _current_slot(session)
    if slot not in (1, 2):
        return []
    mags = _mags(session)
    if mags[slot] <= 0:
        return []
    mags[slot] = int(mags[slot]) - 1
    session.weapon_mags = mags
    return [
        bf.update_property(
            "BattleGroundAvatar",
            "dtsWeaponMagazineBullets",
            bf.dts_weapon_magazine_bullets(mags),
        )
    ]


def parse_shoot_hit_args(args: bytes) -> tuple[int, int]:
    """Extract (target_entity_id, hit_part) from shootHit args.

    Layout after .def: SHOOT_WEAPON_INFO(16) + VECTOR3(12) + ENTITY_ID(4) + HIT_PART(4) + …
    """
    data = bytes(args or b"")
    if len(data) < 32:
        return 0, 0
    target = struct.unpack_from("<i", data, 28)[0]
    hit_part = struct.unpack_from("<i", data, 32)[0] if len(data) >= 36 else 0
    return int(target), int(hit_part)


def mitigate_with_armor(session, raw: float, *, headshot: bool = False) -> float:
    """Apply helmet (head) or vest reduction; wear durability. Proposed ratios from items."""
    package = getattr(session, "match_package", None)
    if package is None or raw <= 0:
        return max(0.0, float(raw))
    remaining = float(raw)
    if headshot and int(getattr(package, "helmet", 0) or 0) > 0:
        red = float(getattr(package, "helmet_reduction", 0.0) or 0.0)
        absorbed = remaining * red
        remaining -= absorbed
        dur = int(getattr(package, "helmet_durability", 0) or 0)
        package.helmet_durability = max(0, dur - int(round(absorbed)))
    elif int(getattr(package, "vest", 0) or 0) > 0:
        red = float(getattr(package, "vest_reduction", 0.0) or 0.0)
        absorbed = remaining * red
        remaining -= absorbed
        dur = int(getattr(package, "vest_durability", 0) or 0)
        package.vest_durability = max(0, dur - int(round(absorbed)))
    return max(0.0, remaining)


def _mark_downed(session, player) -> None:
    """Leave the player at 1 HP, wounded, able to be revived, until the bleed timer."""
    from battle import player_entity as pe
    from battle.combat.heal import sync_player_health_messages

    player.downed = True
    player.health = 1.0
    player.stance = "WOUNDED"
    player.action_state = pe.ACTION_NONE
    for body in sync_player_health_messages(session, 1.0, delta=0.0):
        session.enqueue(body)
    session.enqueue(bf.update_property("BattleGroundAvatar", "pose", bf.i8(3)))
    try:
        session.enqueue(bf.update_property("BattleGroundAvatar", "isWaitReborn", bytes([1])))
    except Exception:
        pass
    session.schedule(DOWNED_BLEED_SECONDS, _bleed_out, session)
    session._log("      [BATTLE] downed — revive within %.0fs" % DOWNED_BLEED_SECONDS)


def clear_downed(session, *, health: float | None = None) -> bool:
    """Stand a downed player back up. Returns False when they were not downed."""
    from battle import player_entity as pe
    from battle.combat.heal import sync_player_health_messages

    player = getattr(session, "player", None)
    if player is None or not getattr(player, "downed", False) or not getattr(player, "alive", False):
        return False
    player.downed = False
    player.stance = pe.STANCE_STANDING
    player.lifecycle = pe.LIFECYCLE_GROUND
    if health is not None:
        player.health = max(1.0, min(float(player.max_health or 100.0), float(health)))
    for body in sync_player_health_messages(session, float(player.health), delta=0.0):
        session.enqueue(body)
    session.enqueue(bf.update_property("BattleGroundAvatar", "pose", bf.i8(bf.POSE_STAND)))
    try:
        session.enqueue(bf.update_property("BattleGroundAvatar", "isWaitReborn", bytes([0])))
    except Exception:
        pass
    session._log("      [BATTLE] revived hp=%.0f" % player.health)
    return True


def _bleed_out(session) -> None:
    player = getattr(session, "player", None)
    if session is None or getattr(session, "closed", False) or player is None:
        return
    if not getattr(player, "downed", False) or not getattr(player, "alive", False):
        return
    player.downed = False
    player.apply_damage(float(player.health))
    from battle.combat.heal import sync_player_health_messages

    for body in sync_player_health_messages(session, 0.0, delta=0.0):
        session.enqueue(body)
    notify_fatal_if_dead(session, reason="bleed")


def apply_damage_to_human(session, raw: float, *, headshot: bool = False, reason="combat") -> float:
    """Damage the local human with armor. A killing blow on the ground downs them for a revive window."""
    from battle import player_entity as pe
    from battle.combat.heal import sync_player_health_messages

    player = getattr(session, "player", None)
    if player is None or not getattr(player, "alive", True):
        return 0.0
    dealt_raw = mitigate_with_armor(session, raw, headshot=headshot)
    if (
        reason in DOWNED_REASONS
        and not getattr(player, "downed", False)
        and player.lifecycle == pe.LIFECYCLE_GROUND
        and dealt_raw >= float(player.health)
        and float(player.health) > 1.0
    ):
        dealt = float(player.health) - 1.0
        _mark_downed(session, player)
        return dealt
    dealt = float(player.apply_damage(dealt_raw))
    bodies = sync_player_health_messages(session, float(player.health), delta=0.0)
    for body in bodies:
        session.enqueue(body)
    notify_fatal_if_dead(session, reason=reason)
    return dealt


def _bot_by_entity(session, eid: int):
    combatants = getattr(session, "combatants", None) or {}
    for bot in combatants.values():
        if getattr(bot, "is_bot", False) and int(getattr(bot, "entity_id", 0) or 0) == int(eid):
            return bot
    return None


def _alive_bots(session) -> list:
    combatants = getattr(session, "combatants", None) or {}
    return [b for b in combatants.values() if getattr(b, "is_bot", False) and getattr(b, "alive", False)]


def _sync_alive_num(session, n: int) -> None:
    space = getattr(session, "space_module", None)
    space_id = getattr(space, "space_id", None) if space is not None else getattr(session, "space_id", bf.SPACE_ID)
    if space is not None and hasattr(space, "defaults") and isinstance(space.defaults, dict):
        space.defaults["aliveNum"] = int(n)
    bots = getattr(session, "bots_module", None)
    if bots is not None:
        bots.alive_num = int(n)
    session.enqueue(
        bf.update_property("BattleGroundSpace", "aliveNum", bf.i32(int(n)), eid=space_id)
    )


def _mitigate_bot(bot, amount: float, *, headshot: bool) -> float:
    """Helmet on a headshot, otherwise the vest. Same ratios as the human package."""
    remaining = float(amount)
    if remaining <= 0:
        return 0.0
    if headshot and int(getattr(bot, "helmet", 0) or 0) > 0:
        red = float(getattr(bot, "helmet_reduction", 0.0) or 0.0)
        absorbed = remaining * red
        remaining -= absorbed
        bot.helmet_durability = max(0, int(getattr(bot, "helmet_durability", 0) or 0) - int(round(absorbed)))
    elif int(getattr(bot, "vest", 0) or 0) > 0:
        red = float(getattr(bot, "vest_reduction", 0.0) or 0.0)
        absorbed = remaining * red
        remaining -= absorbed
        bot.vest_durability = max(0, int(getattr(bot, "vest_durability", 0) or 0) - int(round(absorbed)))
    return max(0.0, remaining)


def damage_bot(session, bot, raw: float, *, headshot: bool = False, scaled: bool = False) -> float:
    """Apply weapon damage to a server-side bot and resolve death.

    ``scaled=True`` means ``raw`` already includes the weapon headshot multiplier.
    ``headshot`` still selects helmet mitigation.
    """
    if bot is None or not getattr(bot, "alive", False):
        return 0.0
    amount = float(raw) if scaled else float(raw) * (HEADSHOT_MULT if headshot else 1.0)
    amount = _mitigate_bot(bot, amount, headshot=headshot)
    dealt = float(bot.apply_damage(amount))
    human = getattr(session, "player", None)
    if human is not None:
        human.damage_dealt = float(getattr(human, "damage_dealt", 0.0)) + dealt
    flow = getattr(session, "flow", None)
    if flow is not None:
        flow.add_damage(dealt=dealt)
    results = getattr(session, "results_module", None)
    if results is not None and hasattr(results, "counters"):
        results.counters.damage = int(getattr(results.counters, "damage", 0) + round(dealt))
        results.counters.hits = int(getattr(results.counters, "hits", 0) + 1)

    if not bot.alive:
        if human is not None:
            human.kills = int(getattr(human, "kills", 0)) + 1
        if flow is not None:
            flow.add_kill(1)
        if results is not None and hasattr(results, "counters"):
            results.counters.kills = int(getattr(results.counters, "kills", 0) + 1)
        session._log(
            "      [BATTLE] combat bot eliminated eid=%s nick=%s kills=%s"
            % (getattr(bot, "entity_id", None), getattr(bot, "nickname", "?"), getattr(human, "kills", 0))
        )
        from battle.bots.behavior import on_bot_died

        on_bot_died(session, bot)
    return dealt


class CombatModule:
    def __init__(self, session):
        self.session = session
        self._fires = 0
        self._hits = 0

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_fire, self._on_fire)
        self.session.combat_module = self
        self.session._log("      [BATTLE] combat module started (weapon table)")

    def _is_fire(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        return call is not None and call.method in FIRE_METHODS | THROW_METHODS

    def _on_fire(self, msgid, payload):
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        if call is None:
            return b""
        if call.method in THROW_METHODS:
            return self._on_throw(call)
        if call.method not in FIRE_METHODS:
            return b""
        player = getattr(self.session, "player", None)
        if player is not None and not player.can_perform_combat_action():
            return b""
        slot = _current_slot(self.session)
        mags = _mags(self.session)
        had = int(mags[slot]) if slot in (1, 2) else 0
        bodies = consume_magazine_round(self.session)
        spent = slot in (1, 2) and had > 0 and int(mags[slot]) == had - 1
        self._fires += 1
        results = getattr(self.session, "results_module", None)
        if results is not None and hasattr(results, "counters"):
            results.counters.fires = int(getattr(results.counters, "fires", 0) + 1)
        if call.method in HIT_METHODS and spent:
            target_eid, hit_part = parse_shoot_hit_args(call.args)
            headshot = hit_part in HEAD_PARTS
            bot = _bot_by_entity(self.session, target_eid)
            if bot is not None:
                origin = getattr(player, "position", None) if player is not None else None
                dist = xz_distance(origin, getattr(bot, "position", None))
                raw = damage_for_weapon(equipped_weapon_id(self.session), dist, headshot=headshot)
                if raw > 0:
                    self._hits += 1
                    damage_bot(self.session, bot, raw, headshot=headshot, scaled=True)
            else:
                self._damage_vehicle(target_eid, equipped_weapon_id(self.session))
            self.session._log(
                "      [BATTLE] combat %s target=%s part=%s bot=%s spent=%s"
                % (call.method, target_eid, hit_part, bot is not None, spent)
            )
        elif call.method in HIT_METHODS and not spent:
            self.session._log("      [BATTLE] combat dry fire (no round in the active magazine)")
        for body in bodies:
            self.session.enqueue(body)
        return b""

    def _damage_vehicle(self, eid: int, weapon_id: int) -> None:
        match = getattr(self.session, "legacy_match", None)
        world = getattr(match, "world", None) if match is not None else None
        vehicles = (world or {}).get("vehicles") or {}
        vehicle = vehicles.get(int(eid))
        if vehicle is None:
            return
        raw = damage_for_weapon(weapon_id, 0.0)
        vehicle["hp"] = max(0, int(vehicle.get("hp", 0)) - int(round(raw)))
        try:
            self.session.enqueue(bf.update_property("LandCar", "hp", bf.i32(int(vehicle["hp"])), eid=int(eid)))
        except Exception:
            pass
        self.session._log("      [BATTLE] vehicle %s hp=%s" % (eid, vehicle["hp"]))
        if vehicle["hp"] <= 0:
            import battle.world.service as world_service

            seat = (world or {}).get("seat")
            if seat and int(seat[0]) == int(eid):
                self.session.enqueue(world_service.get_off(match, int(eid), log=self.session._log))

    def _on_throw(self, call) -> bytes:
        """Grenade cook / throw. The item stays on the ground list until the player throws it."""
        player = getattr(self.session, "player", None)
        if player is not None and not player.can_perform_combat_action():
            return b""
        if call.method == "onDtsWeaponBombPrepare":
            self.session._bomb_cooking = True
            self.session._log("      [BATTLE] grenade cook")
            return b""
        args = bytes(call.args or b"")
        bomb_id = struct.unpack_from("<i", args)[0] if len(args) >= 4 else 0
        package = getattr(self.session, "match_package", None)
        if package is None:
            return b""
        if bomb_id <= 0:
            bomb_id = int(getattr(package, "bomb_weapon", 0) or 0)
        if bomb_id <= 0 or int(package.folded.get(int(bomb_id), 0)) <= 0:
            self.session._log("      [BATTLE] grenade reject (none in bag) id=%s" % bomb_id)
            return b""
        import battle.inventory.items as items_mod

        _taken, bodies = items_mod.deduct_bag_item(self.session, package, int(bomb_id), 1)
        if _taken <= 0:
            self.session._log("      [BATTLE] grenade reject (bag did not give one)")
            return b""
        if int(package.folded.get(int(bomb_id), 0)) <= 0 and int(getattr(package, "bomb_weapon", 0) or 0) == int(bomb_id):
            package.bomb_weapon = 0
            bodies.append(bf.update_property("BattleGroundAvatar", "dtsWeapon4", bf.i32(0)))
            try:
                bodies.append(bf.entity_method(bf.AVATAR_ID, "BattleGroundAvatar", "onDtsBombWeaponUsedUp"))
            except Exception:
                pass
        for body in bodies:
            self.session.enqueue(body)
        pos = tuple(getattr(player, "position", None) or (0.0, 0.0, 0.0))
        self.session._bomb_cooking = False
        self.session.schedule(4.0, _explode, self.session, pos, int(bomb_id))
        self.session._log("      [BATTLE] grenade thrown id=%s" % bomb_id)
        return b""


def _explode(session, pos, bomb_id: int) -> None:
    if session is None or getattr(session, "closed", False):
        return
    combatants = getattr(session, "combatants", None) or {}
    for bot in list(combatants.values()):
        if not getattr(bot, "is_bot", False) or not getattr(bot, "alive", False):
            continue
        dist = xz_distance(pos, getattr(bot, "position", None))
        raw = damage_for_weapon(bomb_id, dist)
        if raw > 0:
            damage_bot(session, bot, raw, headshot=False, scaled=True)
    player = getattr(session, "player", None)
    if player is not None and getattr(player, "alive", False):
        dist = xz_distance(pos, getattr(player, "position", None))
        raw = damage_for_weapon(bomb_id, dist)
        if raw > 0:
            apply_damage_to_human(session, raw, reason="grenade")
    session._log("      [BATTLE] grenade exploded id=%s" % bomb_id)


def register(session):
    mod = CombatModule(session)
    mod.start()
    return mod

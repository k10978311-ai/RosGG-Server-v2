"""DtsProp loot spawn and tryPickUp handling (RO-066).

Creates ground props from ``battle/data/loot.json`` on the match timeline
``play`` phase, validates pickup range, removes the entity, and applies the
same reply chain as ``battle_flow.Match`` (guns → wear slot; other → onAddDtsItem).

Positions and propIDs are gateway data (RO-065), not original RoS balance.
"""

from __future__ import annotations

import json
import math
import os
import pickle
import struct
from pathlib import Path

import battle.wire as bf
import protocol.codecs.bwdefs as bwdefs
from battle import requests as reqs
from battle.timeline import MatchTimeline, load_phase_durations, shared_timeline

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_LOOT_PATH = DATA_DIR / "loot.json"

PICKUP_METHODS = frozenset({"tryPickUp"})
AVATAR_ID = bf.AVATAR_ID


def _env_float(key, default):
    if key in os.environ:
        return float(os.environ[key])
    return float(default)


def dev_loot_enabled():
    """BATTLE_DEV_LOOT (default on): gateway-authored starter pile / entries / generated clusters.

    Set ``BATTLE_DEV_LOOT=off`` to spawn no synthetic loot until real map-loot data exists."""
    return os.environ.get("BATTLE_DEV_LOOT", "on").strip().lower() not in ("0", "off", "false", "no")


def load_loot_config(path=None):
    root = Path(path) if path is not None else DEFAULT_LOOT_PATH
    # pickup_range_xz: 1 unit ~10 cm (run ~55 u/s). Indoor clusters use radius_max ~28; range must
    # cover that or tryPickUp is rejected while the client still shows the prompt.
    cfg = {"map_id": 700, "pickup_range_xz": 120.0, "entries": [], "generated": {}, "building_kit": []}
    if root.is_file():
        raw = json.loads(root.read_text(encoding="utf-8"))
        for key in cfg:
            if key in raw:
                cfg[key] = raw[key]
    cfg["pickup_range_xz"] = _env_float("LOOT_PICKUP_RANGE", cfg["pickup_range_xz"])
    if not dev_loot_enabled():
        # Everything in loot.json is gateway-authored, not original map data (docs/LOOT_AND_PICKUP.md).
        cfg["entries"] = []
        cfg["building_kit"] = []
        cfg["generated"] = {"enabled": False}
    if "BATTLE_MAP" in os.environ:
        cfg["map_id"] = int(os.environ["BATTLE_MAP"])
    return cfg


def xz_distance(ax, az, bx, bz):
    dx = float(ax) - float(bx)
    dz = float(az) - float(bz)
    return math.sqrt(dx * dx + dz * dz)


class PropsModule:
    """Owns DtsProp entities and pickup for one MatchSession."""

    def __init__(self, session, *, loot_data_path=None, timeline=None, own_timeline=None):
        self.session = session
        self.cfg = load_loot_config(loot_data_path)
        # Mobile hitch relief: slightly fewer props, but keep building-density loot usable.
        if os.environ.get("MOBILE_PERF", "off").strip().lower() in ("1", "on", "true", "yes"):
            gen = dict(self.cfg.get("generated") or {})
            gen["items_per_cluster"] = min(int(gen.get("items_per_cluster", 8)), 5)
            gen["max_props"] = min(int(gen.get("max_props", 500)), 220)
            gen["tick"] = max(float(gen.get("tick", 1.0)), 1.25)
            self.cfg["generated"] = gen
        self.pickup_range = float(self.cfg["pickup_range_xz"])
        self.map_id = int(self.cfg["map_id"])
        self.props = {}  # eid -> {prop_id, amount, x, y, z}
        self._local_gun_slots = {1: 0, 2: 0}
        self._building_pile_done = False
        self._loot_cells = set()
        self._last_y = None
        if timeline is not None:
            self.timeline = timeline
            self._owns_timeline = True if own_timeline is None else bool(own_timeline)
        else:
            shared = shared_timeline(session, "space_module", "plane_module", "jump_module", "zone_module")
            if shared is not None:
                self.timeline = shared
                self._owns_timeline = False if own_timeline is None else bool(own_timeline)
            else:
                self.timeline = MatchTimeline(load_phase_durations())
                self._owns_timeline = True if own_timeline is None else bool(own_timeline)

    def start(self):
        if self.session.closed:
            return
        # ItemsModule owns tryPickUp when both are loaded (alphabetical register order).
        if getattr(self.session, "items_module", None) is None:
            self.session.on_inbound(self._is_pickup_request, self._on_pickup_request)
        self.timeline.on_phase("play", self._on_play)
        gen = self.cfg.get("generated") or {}
        flow = getattr(self.session, "flow", None)
        if flow is not None and hasattr(flow, "on_enter"):
            flow.on_enter("ground", self._on_ground)
        elif gen.get("enabled"):
            # No MatchFlow: still arm generated loot on play so standalone tests can exercise it.
            self.timeline.on_phase("play", lambda _p: self._on_ground(_p))
        if self._owns_timeline:
            self.timeline.start(self.session)
        self.session.props_module = self
        self.session._log(
            "      [BATTLE] props module started (%d entries)" % len(self.cfg.get("entries") or [])
        )

    @property
    def gun_slots(self):
        player = getattr(self.session, "player", None)
        if player is not None:
            return player.gun_slots
        return self._local_gun_slots

    def player_xz(self):
        player = getattr(self.session, "player", None)
        pos = getattr(player, "position", None) if player is not None else None
        if pos is not None and len(pos) >= 3 and any(abs(float(v)) >= 1.0 for v in pos):
            return float(pos[0]), float(pos[2])
        zone = getattr(self.session, "zone_module", None)
        if zone is not None and getattr(zone, "_position_set", False):
            return float(zone.pos_x), float(zone.pos_z)
        jump = getattr(self.session, "jump_module", None)
        if jump is not None:
            land = getattr(jump, "land_pos", None)
            if land and len(land) >= 3:
                return float(land[0]), float(land[2])
        return 0.0, 0.0

    def in_pickup_range(self, x, z):
        px, pz = self.player_xz()
        return xz_distance(px, pz, x, z) <= self.pickup_range

    def _on_play(self, _phase):
        if self.session.closed:
            return
        # Absolute starter entries (near default land). Also re-homed to real land on ground.
        for row in self.cfg.get("entries") or []:
            self._spawn_row(row)

    # ---- generated loot around the player (loot.json "generated") ----------------------

    def _on_ground(self, _stage):
        if self.session.closed:
            return
        self._loot_cells = set()
        self._last_y = None
        self.session._log("      [BATTLE] props: generated loot on (landing)")
        # First building-style pile at the real land point (entries are absolute DEFAULT_LAND).
        self.session.schedule(0.15, self._spawn_landing_building_pile)
        # Retry shortly so land_pos / player.position are available after Jump._land_at.
        self.session.schedule(0.25, lambda: self._loot_tick(force=True))
        self.session.schedule(1.0, lambda: self._loot_tick(force=True))

    def _player_pos(self):
        """Best-known (x,y,z) for loot placement. Prefer live player position, else zone/jump land."""
        player = getattr(self.session, "player", None)
        pos = getattr(player, "position", None) if player is not None else None
        if pos and len(pos) >= 3 and any(abs(float(v)) >= 1.0 for v in pos):
            return float(pos[0]), float(pos[1]), float(pos[2])
        zone = getattr(self.session, "zone_module", None)
        if zone is not None and getattr(zone, "_position_set", False):
            y = float(getattr(zone, "pos_y", -677.0) or -677.0)
            return float(zone.pos_x), y, float(zone.pos_z)
        jump = getattr(self.session, "jump_module", None)
        if jump is not None:
            land = getattr(jump, "land_pos", None)
            if land and len(land) >= 3:
                return float(land[0]), float(land[1]), float(land[2])
        return None

    def _spawn_landing_building_pile(self):
        """Classic indoor starter pile at the player's land point (gun/ammo/gear/bag/heal)."""
        if self.session.closed or self._building_pile_done:
            return
        if not dev_loot_enabled():
            self._building_pile_done = True
            return
        pos = self._player_pos()
        if pos is None:
            self.session.schedule(0.35, self._spawn_landing_building_pile)
            return
        self._building_pile_done = True
        cx, cy, cz = pos
        kit = self.cfg.get("building_kit") or [
            {"prop_id": 1001, "amount": 1, "ox": 2.0, "oz": 0.0},
            {"prop_id": 1102, "amount": 30, "ox": 2.4, "oz": 1.2},
            {"prop_id": 1002, "amount": 1, "ox": 0.8, "oz": 2.5},
            {"prop_id": 1101, "amount": 15, "ox": -0.5, "oz": 2.6},
            {"prop_id": 1, "amount": 1, "ox": -2.0, "oz": 1.5},
            {"prop_id": 5, "amount": 1, "ox": -2.4, "oz": 0.2},
            {"prop_id": 8, "amount": 1, "ox": -2.0, "oz": -1.4},
            {"prop_id": 101, "amount": 5, "ox": -0.6, "oz": -2.5},
            {"prop_id": 102, "amount": 1, "ox": 0.8, "oz": -2.6},
            {"prop_id": 105, "amount": 1, "ox": 2.2, "oz": -1.5},
            {"prop_id": 1271, "amount": 1, "ox": 2.5, "oz": -0.3},
            {"prop_id": 1401, "amount": 1, "ox": 1.2, "oz": 1.8},
        ]
        spawned = 0
        for row in kit:
            before = len(self.props)
            self._spawn_row(
                {
                    "prop_id": int(row["prop_id"]),
                    "amount": int(row.get("amount", 1)),
                    "x": cx + float(row.get("ox", 0.0)),
                    "y": cy,
                    "z": cz + float(row.get("oz", 0.0)),
                }
            )
            if len(self.props) > before:
                spawned += 1
        # Mark the land cell so the next tick does not double-fill the same room.
        if not hasattr(self, "_loot_cells") or self._loot_cells is None:
            self._loot_cells = set()
        gen = self.cfg.get("generated") or {}
        size = float(gen.get("cell_size", 100.0))
        self._loot_cells.add((int(cx // size), int(cz // size)))
        self.session._log(
            "      [BATTLE] props building pile at (%.0f,%.0f,%.0f) spawned=%s"
            % (cx, cy, cz, spawned)
        )

    def _loot_tick(self, force=False):
        if self.session.closed:
            return
        gen = self.cfg.get("generated") or {}
        if not gen.get("enabled", True):
            return
        pos = self._player_pos()
        if pos is not None:
            x, y, z = pos
            still = self._last_y is not None and abs(y - self._last_y) <= float(gen.get("still_dy", 8.0))
            self._last_y = y
            size = float(gen.get("cell_size", 100.0))
            cell = (int(x // size), int(z // size))
            if (still or force) and cell not in self._loot_cells and len(self.props) < int(gen.get("max_props", 500)):
                self._loot_cells.add(cell)
                spawned = 0
                for row in generate_cluster(gen, cell, (x, y, z), seed=self._seed()):
                    before = len(self.props)
                    self._spawn_row(row)
                    if len(self.props) > before:
                        spawned += 1
                    ammo_id = bf.GUN_AMMO.get(int(row["prop_id"]))
                    if ammo_id:
                        self._spawn_row({
                            "prop_id": int(ammo_id),
                            "amount": int(bf.GUN_AMMO_GRANT),
                            "x": float(row["x"]) + 1.2,
                            "y": float(row["y"]),
                            "z": float(row["z"]) + 1.2,
                        })
                self.session._log(
                    "      [BATTLE] props loot cell=%s near (%.0f,%.0f,%.0f) spawned=%s"
                    % (cell, x, y, z, spawned)
                )
        elif force:
            self.session._log("      [BATTLE] props loot tick skipped (no player/land position yet)")
        self.session.schedule(float(gen.get("tick", 1.0)), self._loot_tick)

    def _seed(self):
        return int(getattr(self.session, "match_seed", 0) or id(self.session) % 100000)

    def spawn_drop(self, prop_id: int, amount: int = 1, pos=None) -> tuple[int, bytes] | tuple[None, None]:
        """Spawn a DtsProp on the ground (loot / discard / death drop) and return ``(eid, create_body)``."""
        pid = int(prop_id)
        if not bf.package_item_ok(pid):
            return None, None
        if pos is None:
            px, pz = self.player_xz()
            py = -677.0
            player = getattr(self.session, "player", None)
            ppos = getattr(player, "position", None) if player is not None else None
            if ppos and len(ppos) >= 3 and any(abs(float(v)) >= 1.0 for v in ppos):
                px, py, pz = float(ppos[0]), float(ppos[1]), float(ppos[2])
                # Drop a step in front of the player so the Nearby list can show it.
                # Nothing here adds the item to the bag; pickup is tryPickUp only.
                yaw = float(getattr(player, "rotation", 0.0) or 0.0)
                px += math.cos(yaw) * 12.0
                pz += math.sin(yaw) * 12.0
            else:
                jump = getattr(self.session, "jump_module", None)
                land = getattr(jump, "land_pos", None) if jump is not None else None
                if land and len(land) >= 3:
                    py = float(land[1])
            pos = (px, py, pz)
        x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
        amt = max(1, int(amount))
        eid = self.session.alloc_prop_id()
        self.props[eid] = {"prop_id": pid, "amount": amt, "x": x, "y": y, "z": z}
        body = bf.create_entity(
            eid,
            "DtsProp",
            pos=(x, y, z),
            values={
                "mapID": bf.i32(self.map_id),
                "propID": bf.i32(pid),
                "amount": bf.i32(amt),
            },
        )
        return eid, body

    def _spawn_row(self, row):
        prop_id = int(row["prop_id"])
        if not bf.package_item_ok(prop_id):
            self.session._log(
                "      [BATTLE] props skip spawn cosmetic propID=%s (not package loot)" % prop_id
            )
            return
        eid, body = self.spawn_drop(
            prop_id,
            int(row.get("amount", 1)),
            pos=(float(row["x"]), float(row["y"]), float(row["z"])),
        )
        if eid is None:
            return
        self.session.enqueue(body)
        self.session._log(
            "      [BATTLE] props spawn eid=%s propID=%s at (%.1f,%.1f,%.1f)"
            % (eid, prop_id, float(row["x"]), float(row["y"]), float(row["z"]))
        )

    def _is_pickup_request(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        return (
            call is not None
            and call.entity == "DtsProp"
            and call.method in PICKUP_METHODS
        )

    def _on_pickup_request(self, msgid, payload):
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        if call is None or call.method not in PICKUP_METHODS:
            return b""
        eid = int(call.entity_id)
        row = self.props.get(eid)
        if row is None:
            self.session._log("      [BATTLE] props reject pickup missing eid=%s" % eid)
            return b""
        if not self.in_pickup_range(row["x"], row["z"]):
            self.session._log("      [BATTLE] props reject pickup out of range eid=%s" % eid)
            return b""
        return self._apply_pickup(eid, row)

    def _apply_pickup(self, eid, row):
        prop_id = int(row["prop_id"])
        amount = int(row["amount"])
        if not bf.package_item_ok(prop_id):
            del self.props[eid]
            self.session.enqueue(bf.leave_aoi(eid))
            self.session._log(
                "      [BATTLE] props reject pickup cosmetic propID=%s" % prop_id
            )
            return b""
        del self.props[eid]
        bodies = [bf.leave_aoi(eid)]
        if bf.prop_type(prop_id) == "Gun":
            slot = next((s for s in (1, 2) if not self.gun_slots[s]), 1)
            self.gun_slots[slot] = prop_id
            bodies.extend(
                [
                    bf.update_property(
                        "BattleGroundAvatar", "dtsWeapon%d" % slot, bf.weapon_item(prop_id)
                    ),
                    bf.update_property(
                        "BattleGroundAvatar", "dtsCurWeapon", bf.i32(slot)
                    ),
                    bf.entity_method(
                        AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(slot)
                    ),
                    bf.entity_method(
                        AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"
                    ),
                ]
            )
            ammo_id = bf.GUN_AMMO.get(int(prop_id))
            if ammo_id:
                import battle.inventory.items as items_mod
                import battle.weapons.reload as reload_mod
                grant = int(bf.GUN_AMMO_GRANT)
                package = getattr(self.session, "match_package", None)
                if package is not None:
                    _n, add_bodies = items_mod.grant_bag_item(self.session, package, int(ammo_id), grant)
                    bodies.extend(add_bodies)
                else:
                    bodies.append(items_mod.encode_on_add_dts_item(ammo_id, grant))
                self.session._equip_cur_slot = slot
                equip = getattr(self.session, "equip_module", None)
                if equip is not None:
                    equip.current_slot = slot
                bodies.extend(reload_mod.apply_reload(self.session, slot=slot, auto=True))
        else:
            import battle.inventory.items as items_mod
            package = getattr(self.session, "match_package", None)
            if package is not None:
                _n, add_bodies = items_mod.grant_bag_item(self.session, package, prop_id, amount)
                bodies.extend(add_bodies)
            else:
                info = bwdefs.blob(pickle.dumps({"ex_tm": 0}, protocol=2))
                item = bwdefs.blob(os.urandom(16)) + bf.i32(amount) + info + bf.i32(0)
                add = bf.i32(prop_id) + struct.pack("<I", 1) + item + bf.i8(0) + bf.i32(0)
                bodies.append(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onAddDtsItem", add))
            bodies.append(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"))
        for body in bodies:
            self.session.enqueue(body)
        self.session._log(
            "      [BATTLE] props pickup eid=%s propID=%s (%s)"
            % (eid, prop_id, bf.prop_type(prop_id))
        )
        return b""


def generate_cluster(gen, cell, center, *, seed=0):
    """Rows {prop_id, amount, x, y, z} for one loot cell around center (deterministic per seed and cell).

    Radii default to a tight indoor / building room feel (not a wide open-field ring).
    """
    import math
    import random

    pool = [
        tuple(int(v) for v in r)
        for r in (gen.get("pool") or [])
        if bf.package_item_ok(int(r[0]))
    ]
    if not pool:
        return []
    rng = random.Random(hash((int(seed), int(cell[0]), int(cell[1]))) & 0xFFFFFFFF)
    weights = [max(1, w) for _p, _a, w in pool]
    n = int(gen.get("items_per_cluster", 8))
    rmin, rmax = float(gen.get("radius_min", 4.0)), float(gen.get("radius_max", 28.0))
    cx, cy, cz = center
    rows = []
    for k in range(n):
        prop_id, amount, _w = rng.choices(pool, weights=weights)[0]
        a = 2 * math.pi * (k + rng.random() * 0.6) / max(n, 1)
        r = rng.uniform(rmin, rmax)
        x, z = cx + r * math.cos(a), cz + r * math.sin(a)
        rows.append({"prop_id": prop_id, "amount": amount, "x": x, "y": cy, "z": z})
    return rows


def drop_combatant_loadout(session, combatant) -> int:
    """Drop match-only gear as ground props. Account inventory is not touched.

    Safe to call twice: the second call drops nothing.
    """
    if combatant is None or getattr(combatant, "_loot_dropped", False):
        return 0
    combatant._loot_dropped = True
    stacks: dict[int, int] = {}

    def add(pid, n):
        pid = int(pid or 0)
        n = int(n or 0)
        if pid > 0 and n > 0 and pid != 1301:
            stacks[pid] = stacks.get(pid, 0) + n

    human = combatant is getattr(session, "player", None)
    pkg = getattr(session, "match_package", None) if human else None
    slots = (pkg.gun_slots if pkg is not None else None) or getattr(combatant, "gun_slots", None) or {}
    if human:
        mags = getattr(session, "weapon_mags", None) or []
        for slot, wid in list(slots.items()):
            mag = 0
            try:
                mag = int(mags[int(slot)])
            except (TypeError, ValueError, IndexError):
                mag = 0
            ammo = bf.GUN_AMMO.get(int(wid or 0))
            if mag and ammo:
                add(ammo, mag)
            add(wid, 1)
            slots[slot] = 0
        if isinstance(mags, list):
            for i in range(len(mags)):
                mags[i] = 0
        if pkg is not None:
            for pid, n in list(getattr(pkg, "folded", {}).items()):
                add(pid, n)
            pkg.folded.clear()
            for attr in ("helmet", "vest", "backpack", "bomb_weapon"):
                add(getattr(pkg, attr, 0), 1)
                setattr(pkg, attr, 0)
            cold = int(getattr(pkg, "cold_weapon", 0) or 0)
            if cold not in (0, 1301):
                add(cold, 1)
                pkg.cold_weapon = 1301
    else:
        mags = getattr(combatant, "mags", None) or {}
        for slot, wid in list(slots.items()):
            mag = int(mags.get(str(slot), 0) or 0)
            ammo = bf.GUN_AMMO.get(int(wid or 0))
            if mag and ammo:
                add(ammo, mag)
            add(wid, 1)
            slots[slot] = 0
            mags[str(slot)] = 0
        for attr in ("helmet", "vest"):
            add(getattr(combatant, attr, 0), 1)
            setattr(combatant, attr, 0)
    inv = getattr(combatant, "battle_inventory", None)
    if isinstance(inv, dict):
        for key, n in list(inv.items()):
            add(key, n)
        inv.clear()
    props = getattr(session, "props_module", None)
    if props is None or not hasattr(props, "spawn_drop"):
        return 0
    pos = getattr(combatant, "position", None)
    spawned = 0
    for pid, n in stacks.items():
        _eid, body = props.spawn_drop(int(pid), int(n), pos=pos)
        if body:
            session.enqueue(body)
            spawned += 1
    return spawned


def register(session):
    mod = PropsModule(session)
    mod.start()
    return mod
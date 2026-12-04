"""Battle package: stacks, weight capacity, UUIDs, gear & pickup (RO-077+).

``MatchPackage`` is the authoritative in-match bag and gear state. ``ItemsModule`` registers
before ``props`` (alphabetical filename order) and owns ``tryPickUp`` when both are loaded.
"""

from __future__ import annotations

import json
import os
import pickle
import struct
import uuid
from pathlib import Path

import battle.wire as bf
import protocol.codecs.bwdefs as bwdefs
from battle import requests as reqs
from battle.timeline import shared_timeline

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_AMOUNTS_PATH = DATA_DIR / "item_amounts.json"

PICKUP_METHODS = frozenset({"tryPickUp"})
AVATAR_ID = bf.AVATAR_ID

ATTACHMENT_FIELDS = ("muzzle", "barrel", "magazine", "gun_stock", "telescope", "hangdown")
FIELD_CODES = {name: idx for idx, name in enumerate(ATTACHMENT_FIELDS)}

# RoS shield durability and damage-absorption ratios by helmet / vest item id.
HELMET_STATS = {
    1: (80, 0.30),
    2: (150, 0.40),
    3: (230, 0.55),
    4: (230, 0.55),
}
VEST_STATS = {
    5: (200, 0.30),
    6: (220, 0.40),
    7: (250, 0.55),
}
BACKPACK_BONUS = {
    8: 100.0,
    9: 200.0,
    10: 300.0,
    12: 300.0,
    13: 300.0,
}
DIRECT_EQUIP_TYPES = frozenset({"Gun", "bulletProofHelmet", "bulletProofVest", "Package", "ColdWeapon"})
ATTACHMENT_TYPES = frozenset({"GunComponentNumeric", "GunComponentAim"})


def _env_int(key, default):
    if key in os.environ:
        return int(os.environ[key])
    return int(default)


def load_item_amounts(path=None):
    root = Path(path) if path is not None else DEFAULT_AMOUNTS_PATH
    cfg = {
        "package_grid_limit": 300,
        "default_stack_cap": 1,
        "default_max_stacks": 2,
        "fold_by_default": True,
        "base_weight_limit": 0.0,
        "backpack_bonus": {},
        "props": {},
    }
    if root.is_file():
        raw = json.loads(root.read_text(encoding="utf-8"))
        for key in cfg:
            if key in raw:
                cfg[key] = raw[key]
    cfg["package_grid_limit"] = _env_int("PACKAGE_GRID_LIMIT", cfg["package_grid_limit"])
    cfg["default_stack_cap"] = _env_int("DEFAULT_STACK_CAP", cfg["default_stack_cap"])
    return cfg


def prop_meta(cfg, prop_id: int) -> dict:
    entry = dict((cfg.get("props") or {}).get(str(prop_id)) or {})
    entry.setdefault("stack_cap", int(cfg.get("default_stack_cap", 1)))
    entry.setdefault("folded", bool(cfg.get("fold_by_default", True)))
    entry.setdefault("weight", 0.0)
    cap = max(1, int(entry["stack_cap"]))
    stacks = int(entry.get("max_stacks", cfg.get("default_max_stacks", 2)))
    entry.setdefault("max_total", cap * max(1, stacks))
    return entry


def parse_try_pickup_args(args: bytes) -> tuple[int, bool]:
    """Decode tryPickUp(INT32, BOOL). qty <= 1 means take max allowed (captured mode)."""
    data = bytes(args or b"")
    if len(data) < 4:
        return 0, True
    qty = struct.unpack_from("<i", data, 0)[0]
    flag = True
    if len(data) >= 5:
        flag = data[4] != 0
    if qty <= 1:
        return 0, flag
    return int(qty), flag


def _blank_attachments() -> dict[str, int]:
    return {field: 0 for field in ATTACHMENT_FIELDS}


def _safety_stats(cfg: dict, prop_id: int, default_table: dict[int, tuple[int, float]]) -> tuple[int, float]:
    meta = (cfg.get("props") or {}).get(str(prop_id)) or {}
    d_dur, d_red = default_table.get(int(prop_id), (100, 0.30))
    return int(meta.get("durability", d_dur)), float(meta.get("reduction", d_red))


def _drop_ground(session, props, prop_id: int, amount: int = 1) -> bytes | None:
    """Spawn a ground DtsProp via PropsModule.spawn_drop (or fallback) and return its createEntity bytes."""
    if int(prop_id) <= 0 or not bf.package_item_ok(int(prop_id)):
        return None
    if props is None:
        return None
    if hasattr(props, "spawn_drop"):
        _eid, body = props.spawn_drop(int(prop_id), int(amount))
        return body
    px, pz = props.player_xz() if hasattr(props, "player_xz") else (0.0, 0.0)
    eid = session.alloc_prop_id()
    props.props[eid] = {"prop_id": int(prop_id), "amount": int(amount), "x": px, "y": -677.0, "z": pz}
    return bf.create_entity(
        eid,
        "DtsProp",
        pos=(px, -677.0, pz),
        values={"mapID": bf.i32(props.map_id), "propID": bf.i32(int(prop_id)), "amount": bf.i32(int(amount))},
    )


class MatchPackage:
    """Authoritative in-match dtsItemPackage + equipped weapons/armor mirror."""

    def __init__(self, cfg, *, gun_slots=None):
        self.cfg = cfg
        self.folded: dict[int, int] = {}
        self.item_uuids: dict[int, list[bytes]] = {}
        self.gun_slots = gun_slots if gun_slots is not None else {1: 0, 2: 0}
        self.gun_attachments: dict[int, dict[str, int]] = {1: _blank_attachments(), 2: _blank_attachments()}
        self.cold_weapon: int = 1301
        self.bomb_weapon: int = 0
        self.helmet: int = 0
        self.helmet_durability: int = 0
        self.helmet_max_durability: int = 0
        self.helmet_reduction: float = 0.0
        self.vest: int = 0
        self.vest_durability: int = 0
        self.vest_max_durability: int = 0
        self.vest_reduction: float = 0.0
        self.backpack: int = 0

    def stack_cap(self, prop_id: int) -> int:
        return int(prop_meta(self.cfg, prop_id)["stack_cap"])

    def is_folded(self, prop_id: int) -> bool:
        return bool(prop_meta(self.cfg, prop_id)["folded"]) and bf.prop_type(prop_id) != "Gun"

    def item_weight(self, prop_id: int) -> float:
        return max(0.0, float(prop_meta(self.cfg, prop_id).get("weight", 0.0)))

    def weight_limit(self) -> float | None:
        base = float(self.cfg.get("base_weight_limit") or 0.0)
        if base <= 0.0:
            return None
        bonus_tbl = self.cfg.get("backpack_bonus") or BACKPACK_BONUS
        bonus = float(bonus_tbl.get(str(self.backpack), bonus_tbl.get(self.backpack, 0.0)) or 0.0)
        return base + bonus

    def weight_used(self) -> float:
        return sum(float(cnt) * self.item_weight(pid) for pid, cnt in self.folded.items() if cnt > 0)

    def _stack_count(self, prop_id: int, total: int) -> int:
        if total <= 0:
            return 0
        cap = max(1, self.stack_cap(prop_id))
        return (int(total) + cap - 1) // cap

    def grid_used(self) -> int:
        guns = sum(1 for s in (1, 2) if self.gun_slots.get(s))
        stacks = sum(self._stack_count(pid, cnt) for pid, cnt in self.folded.items())
        return stacks + guns

    def room_in_stack(self, prop_id: int) -> int:
        pid = int(prop_id)
        meta = prop_meta(self.cfg, pid)
        cap = max(1, int(meta["stack_cap"]))
        max_total = int(meta["max_total"])
        have = int(self.folded.get(pid, 0))
        if have >= max_total:
            return 0
        partial = have % cap
        # A full grid refuses a new stack: either a new item type, or more of an
        # item whose last stack is already full.
        if self.grid_used() >= int(self.cfg.get("package_grid_limit", 300)) and partial == 0:
            return 0
        slot_room = (cap - partial) if partial else cap
        room = min(slot_room, max_total - have)
        limit = self.weight_limit()
        if limit is not None:
            unit_w = self.item_weight(pid)
            if unit_w > 0.0:
                free_w = max(0.0, limit - self.weight_used())
                by_weight = int((free_w + 1e-6) // unit_w)
                room = min(room, by_weight)
        return max(0, room)

    def can_reserve_grid(self, prop_id: int) -> bool:
        ptype = bf.prop_type(int(prop_id))
        return ptype in DIRECT_EQUIP_TYPES or self.room_in_stack(prop_id) > 0

    def compute_take(self, prop_id: int, ground_amount: int, request_qty: int) -> int:
        ground_amount = max(0, int(ground_amount))
        if ground_amount <= 0 or not bf.package_item_ok(prop_id):
            return 0
        if bf.prop_type(prop_id) in DIRECT_EQUIP_TYPES:
            return 1
        if not self.can_reserve_grid(prop_id) and int(prop_id) not in self.folded:
            return 0
        room = self.room_in_stack(prop_id)
        if room <= 0:
            return 0
        want = ground_amount if request_qty <= 0 else min(request_qty, ground_amount)
        return min(want, room)

    def add_folded(self, prop_id: int, count: int, *, uuid_bytes: bytes | None = None) -> int:
        """Add ``count`` units of ``prop_id`` to the bag (recording UUIDs for non-folded items)."""
        count = max(0, int(count))
        if count <= 0:
            return 0
        pid = int(prop_id)
        self.folded[pid] = int(self.folded.get(pid, 0)) + count
        uids = self.item_uuids.setdefault(pid, [])
        if self.is_folded(pid):
            if not uids:
                uids.append(bytes(uuid_bytes or uuid.uuid4().bytes))
        else:
            for idx in range(count):
                uids.append(bytes(uuid_bytes) if (idx == 0 and uuid_bytes) else uuid.uuid4().bytes)
        return count

    def remove_item(self, prop_id: int, count: int = 1, *, uuid_bytes: bytes | None = None) -> tuple[int, list[bytes]]:
        """Deduct up to ``count`` units of ``prop_id`` from the bag and return ``(taken, removed_uuids)``."""
        pid = int(prop_id)
        have = int(self.folded.get(pid, 0))
        take = min(max(0, int(count)), have)
        if take <= 0:
            return 0, []
        left = have - take
        if left > 0:
            self.folded[pid] = left
        else:
            self.folded.pop(pid, None)
        uids = self.item_uuids.setdefault(pid, [])
        removed: list[bytes] = []
        if self.is_folded(pid):
            if left <= 0:
                removed.extend(uids)
                self.item_uuids.pop(pid, None)
        else:
            if uuid_bytes:
                target = bytes(uuid_bytes)
                if target in uids:
                    uids.remove(target)
                    removed.append(target)
            while len(removed) < take:
                if uids:
                    removed.append(uids.pop(0))
                else:
                    removed.append(uuid.uuid4().bytes)
            if left <= 0:
                self.item_uuids.pop(pid, None)
        return take, removed

    def dts_package_items(self) -> list[tuple[bytes, int, int]]:
        """Return ``[(uuid_bytes, itemID, count), ...]`` matching DTS_PACKAGE3."""
        out: list[tuple[bytes, int, int]] = []
        for pid, total in sorted(self.folded.items()):
            if total <= 0:
                continue
            uids = self.item_uuids.setdefault(pid, [])
            if self.is_folded(pid):
                if not uids:
                    uids.append(uuid.uuid4().bytes)
                out.append((uids[0], pid, total))
            else:
                while len(uids) < total:
                    uids.append(uuid.uuid4().bytes)
                for uid in uids[:total]:
                    out.append((uid, pid, 1))
        return out

    def weapon_item_bytes(self, slot: int) -> bytes:
        wid = int(self.gun_slots.get(int(slot), 0) or 0)
        att = self.gun_attachments.get(int(slot), {}) if wid > 0 else {}
        return bf.weapon_item(
            wid,
            muzzle=att.get("muzzle", 0),
            barrel=att.get("barrel", 0),
            magazine=att.get("magazine", 0),
            gun_stock=att.get("gun_stock", 0),
            telescope=att.get("telescope", 0),
            hangdown=att.get("hangdown", 0),
        )


def encode_item_data_convert(amount: int, *, uuid_bytes: bytes | None = None) -> bytes:
    info = bwdefs.blob(pickle.dumps({"ex_tm": 0}, protocol=2))
    uid = bytes(uuid_bytes) if uuid_bytes else uuid.uuid4().bytes
    return bwdefs.blob(uid) + bf.i32(int(amount)) + info + bf.i32(0)


def encode_on_add_dts_item(prop_id: int, amount: int, *, uuid_bytes: bytes | None = None) -> bytes:
    item = encode_item_data_convert(amount, uuid_bytes=uuid_bytes)
    add = bf.i32(int(prop_id)) + struct.pack("<I", 1) + item + bf.i8(0) + bf.i32(0)
    return bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onAddDtsItem", add)


def encode_sync_amount(prop_eid: int, remainder: int) -> bytes:
    return bf.entity_method(int(prop_eid), "DtsProp", "syncAmount", bf.i32(int(remainder)))


def encode_amount_property(prop_eid: int, remainder: int) -> bytes:
    return bf.update_property("DtsProp", "amount", bf.i32(int(remainder)), eid=int(prop_eid))


def sync_player_inventory(session, package: MatchPackage, prop_id: int | None = None) -> None:
    player = getattr(session, "player", None)
    if player is None:
        return
    if prop_id is not None:
        cnt = int(package.folded.get(int(prop_id), 0))
        if cnt > 0:
            player.battle_inventory[str(int(prop_id))] = cnt
        else:
            player.battle_inventory.pop(str(int(prop_id)), None)


def package_capacity_body(package: MatchPackage) -> bytes | None:
    """Full ``dtsItemPackage`` snapshot (item list + capacity). Always send after bag mutations."""
    limit = package.weight_limit()
    cap = int(round(limit)) if limit is not None else int(package.cfg.get("package_grid_limit", 300))
    try:
        return bf.update_property(
            "BattleGroundAvatar",
            "dtsItemPackage",
            bf.dts_package_payload(package.dts_package_items(), cap),
        )
    except Exception:
        return None


def grant_bag_item(session, package: MatchPackage, prop_id: int, count: int) -> tuple[int, list[bytes]]:
    """Add ``count`` units of ``prop_id`` to ``package`` and build client bag updates."""
    pid = int(prop_id)
    cnt = max(0, int(count))
    if cnt <= 0:
        return 0, []
    bodies: list[bytes] = []
    if package.is_folded(pid):
        package.add_folded(pid, cnt)
        uid = package.item_uuids.get(pid, [None])[0]
        bodies.append(encode_on_add_dts_item(pid, cnt, uuid_bytes=uid))
    else:
        before = len(package.item_uuids.get(pid, []))
        package.add_folded(pid, cnt)
        for uid in (package.item_uuids.get(pid) or [])[before:before + cnt]:
            bodies.append(encode_on_add_dts_item(pid, 1, uuid_bytes=uid))
    sync_player_inventory(session, package, pid)
    snap = package_capacity_body(package)
    if snap:
        bodies.append(snap)
    return cnt, bodies


def deduct_bag_item(
    session,
    package: MatchPackage,
    prop_id: int,
    count: int = 1,
    *,
    uuid_bytes: bytes | None = None,
) -> tuple[int, list[bytes]]:
    """Deduct ``count`` units of ``prop_id`` from ``package`` and build bag del + snapshot."""
    pid = int(prop_id)
    taken, removed_uids = package.remove_item(pid, count, uuid_bytes=uuid_bytes)
    if taken <= 0:
        return 0, []
    sync_player_inventory(session, package, pid)
    bodies: list[bytes] = []
    if package.is_folded(pid):
        bodies.append(
            bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onDelDtsFoldedItem", struct.pack("<ii", pid, taken))
        )
    else:
        bodies.extend(
            bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onDelDtsItem", bf.i32(pid) + bwdefs.blob(uid))
            for uid in removed_uids
        )
    snap = package_capacity_body(package)
    if snap:
        bodies.append(snap)
    return taken, bodies


class ItemsModule:
    """Owns MatchPackage and tryPickUp replies."""

    def __init__(self, session, *, amounts_path=None):
        self.session = session
        self.cfg = load_item_amounts(amounts_path)
        player = getattr(session, "player", None)
        slots = player.gun_slots if player is not None else {1: 0, 2: 0}
        self.package = MatchPackage(self.cfg, gun_slots=slots)
        session.match_package = self.package
        session.items_module = self

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_pickup, self._on_pickup)
        tl = shared_timeline(self.session, "space_module", "plane_module", "jump_module", "zone_module", "props_module")
        if tl is not None:
            tl.on_phase("play", self._on_play)
        flow = getattr(self.session, "flow", None)
        if flow is not None and hasattr(flow, "on_enter"):
            flow.on_enter("ground", self._on_ground)
        self.session.items_module = self
        self.session._log(
            "      [BATTLE] items module started (grid_limit=%s base_cap=%s)"
            % (self.cfg["package_grid_limit"], int(self.cfg.get("base_weight_limit") or 0))
        )

    def _push_package_snapshot(self, reason=""):
        if self.session.closed:
            return
        cap_body = package_capacity_body(self.package)
        if cap_body:
            self.session.enqueue(cap_body)
            if reason:
                self.session._log(
                    "      [BATTLE] items bag sync (%s) cap=%s backpack=%s"
                    % (reason, self.package.weight_limit(), self.package.backpack)
                )

    def _on_play(self, _phase):
        self._push_package_snapshot("play")

    def _on_ground(self, _stage):
        # Re-send empty bag + base capacity 150 when the player lands so the HUD unlocks.
        self._push_package_snapshot("ground")

    def _props_mod(self):
        return getattr(self.session, "props_module", None)

    def _is_pickup(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        return call is not None and call.entity == "DtsProp" and call.method in PICKUP_METHODS

    def _on_pickup(self, msgid, payload):
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        if call is None or call.method not in PICKUP_METHODS:
            return b""
        props = self._props_mod()
        if props is None:
            self.session._log("      [BATTLE] items reject pickup (no props_module)")
            return b""
        eid = int(call.entity_id)
        row = props.props.get(eid)
        if row is None:
            self.session._log("      [BATTLE] items reject pickup missing eid=%s" % eid)
            return b""
        if not props.in_pickup_range(row["x"], row["z"]):
            self.session._log("      [BATTLE] items reject pickup out of range eid=%s" % eid)
            return b""
        req_qty, _flag = parse_try_pickup_args(call.args)
        prop_id = int(row["prop_id"])
        ground = int(row["amount"])
        take = self.package.compute_take(prop_id, ground, req_qty)
        if take <= 0 or take > ground:
            self.session._log(
                "      [BATTLE] items reject pickup prop=%s ground=%s req=%s" % (prop_id, ground, req_qty)
            )
            return b""
        bodies = self._apply_take(props, eid, row, prop_id, ground, take)
        for body in bodies:
            self.session.enqueue(body)
        self.session._log(
            "      [BATTLE] items pickup eid=%s propID=%s take=%s/%s (%s)"
            % (eid, prop_id, take, ground, bf.prop_type(prop_id))
        )
        return b""

    def _pick_gun_slot(self) -> int:
        empty = next((s for s in (1, 2) if not self.package.gun_slots[s]), None)
        if empty is not None:
            return empty
        equip = getattr(self.session, "equip_module", None)
        cur = int(getattr(equip, "current_slot", getattr(self.session, "_equip_cur_slot", 0)) or 0)
        return cur if cur in (1, 2) else 1

    def _apply_gun_take(self, props, eid: int, prop_id: int) -> list[bytes]:
        slot = self._pick_gun_slot()
        old_gun = int(self.package.gun_slots.get(slot, 0) or 0)
        bodies: list[bytes] = [bf.leave_aoi(eid)]
        del props.props[eid]

        if old_gun > 0:
            drop_gun = _drop_ground(self.session, props, old_gun, 1)
            if drop_gun:
                bodies.append(drop_gun)
            atts = self.package.gun_attachments.get(slot, {})
            for field in ATTACHMENT_FIELDS:
                cid = int(atts.get(field, 0) or 0)
                if cid > 0:
                    atts[field] = 0
                    drop_att = _drop_ground(self.session, props, cid, 1)
                    if drop_att:
                        bodies.append(drop_att)
            mags = getattr(self.session, "weapon_mags", None)
            if isinstance(mags, list) and len(mags) >= 12 and mags[slot] > 0:
                mags[slot] = 0
                bodies.append(
                    bf.update_property("BattleGroundAvatar", "dtsWeaponMagazineBullets", bf.dts_weapon_magazine_bullets(mags))
                )

        self.package.gun_slots[slot] = prop_id
        props.gun_slots[slot] = prop_id
        player = getattr(self.session, "player", None)
        if player is not None:
            player.gun_slots[slot] = prop_id
        equip = getattr(self.session, "equip_module", None)
        if equip is not None:
            equip.current_slot = slot
        self.session._equip_cur_slot = slot
        bodies.extend(
            [
                bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % slot, self.package.weapon_item_bytes(slot)),
                bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(slot)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(slot)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"),
            ]
        )
        ammo_id = bf.GUN_AMMO.get(int(prop_id))
        if ammo_id:
            grant_target = int(bf.GUN_AMMO_GRANT)
            room = self.package.compute_take(int(ammo_id), grant_target, 0)
            grant = min(grant_target, room) if self.package.weight_limit() is not None else grant_target
            if grant > 0:
                _added, add_bodies = grant_bag_item(self.session, self.package, int(ammo_id), grant)
                bodies.extend(add_bodies)
                self.session._log("      [BATTLE] items gun ammo grant prop=%s ammo=%s x%s" % (prop_id, ammo_id, grant))
            # Mag starts empty on the client (0/0). Fill from the bag grant so HUD is N/N
            # immediately — same path as props._apply_pickup (reload.py apply_reload auto=True).
            import battle.weapons.reload as reload_mod

            bodies.extend(reload_mod.apply_reload(self.session, slot=slot, auto=True))
        return bodies

    def _apply_gear_take(self, props, eid: int, prop_id: int, ptype: str) -> list[bytes]:
        bodies: list[bytes] = [bf.leave_aoi(eid)]
        del props.props[eid]
        player = getattr(self.session, "player", None)
        if ptype == "bulletProofHelmet":
            old = self.package.helmet
            if old > 0:
                drop = _drop_ground(self.session, props, old, 1)
                if drop:
                    bodies.append(drop)
            dur, red = _safety_stats(self.cfg, prop_id, HELMET_STATS)
            self.package.helmet = prop_id
            self.package.helmet_durability = dur
            self.package.helmet_max_durability = dur
            self.package.helmet_reduction = red
            if player is not None:
                player.equipment["helmet"] = {"id": prop_id, "durability": dur, "max_durability": dur, "reduction": red}
            bodies.extend(
                [
                    bf.update_property("BattleGroundAvatar", "dtsHelmet", bf.i32(prop_id)),
                    bf.update_property("BattleGroundAvatar", "bullletProofHelmet", bf.safety_gear_item(prop_id, dur)),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsSafetyGear", bwdefs.blob(b"helmet")),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"),
                ]
            )
            return bodies

        if ptype == "bulletProofVest":
            old = self.package.vest
            if old > 0:
                drop = _drop_ground(self.session, props, old, 1)
                if drop:
                    bodies.append(drop)
            dur, red = _safety_stats(self.cfg, prop_id, VEST_STATS)
            self.package.vest = prop_id
            self.package.vest_durability = dur
            self.package.vest_max_durability = dur
            self.package.vest_reduction = red
            if player is not None:
                player.equipment["armor"] = {"id": prop_id, "durability": dur, "max_durability": dur, "reduction": red}
            bodies.extend(
                [
                    bf.update_property("BattleGroundAvatar", "dtsVest", bf.i32(prop_id)),
                    bf.update_property("BattleGroundAvatar", "bullletProofVest", bf.safety_gear_item(prop_id, dur)),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsSafetyGear", bwdefs.blob(b"vest")),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"),
                ]
            )
            return bodies

        if ptype == "Package":
            old = self.package.backpack
            if old > 0:
                drop = _drop_ground(self.session, props, old, 1)
                if drop:
                    bodies.append(drop)
            self.package.backpack = prop_id
            if player is not None:
                player.equipment["backpack"] = prop_id
            bodies.append(bf.update_property("BattleGroundAvatar", "dtsPackage", bf.i32(prop_id)))
            cap_body = package_capacity_body(self.package)
            if cap_body:
                bodies.append(cap_body)
            bodies.extend(
                [
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsPackage"),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"),
                ]
            )
            return bodies

        # ColdWeapon -> dtsWeapon3
        old_cold = self.package.cold_weapon
        if old_cold > 1301:
            drop = _drop_ground(self.session, props, old_cold, 1)
            if drop:
                bodies.append(drop)
        self.package.cold_weapon = prop_id
        if player is not None:
            player.equipment["cold_weapon"] = prop_id
        bodies.extend(
            [
                bf.update_property("BattleGroundAvatar", "dtsWeapon3", bf.i32(prop_id)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(3)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"),
            ]
        )
        return bodies

    def _apply_take(self, props, eid, row, prop_id, ground, take):
        ptype = bf.prop_type(prop_id)
        if ptype == "Gun":
            return self._apply_gun_take(props, eid, prop_id)
        if ptype in ("bulletProofHelmet", "bulletProofVest", "Package", "ColdWeapon"):
            return self._apply_gear_take(props, eid, prop_id, ptype)

        remainder = ground - take
        bodies: list[bytes] = []
        _added, add_bodies = grant_bag_item(self.session, self.package, prop_id, take)
        bodies.extend(add_bodies)
        if ptype == "BombWeapon" and self.package.bomb_weapon == 0:
            self.package.bomb_weapon = prop_id
            bodies.append(bf.update_property("BattleGroundAvatar", "dtsWeapon4", bf.i32(prop_id)))
        bodies.append(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onPickUpPropEntity"))
        if remainder <= 0:
            bodies.insert(0, bf.leave_aoi(eid))
            del props.props[eid]
        else:
            row["amount"] = remainder
            bodies.insert(0, encode_sync_amount(eid, remainder))
            bodies.insert(1, encode_amount_property(eid, remainder))
        return bodies


def register(session):
    mod = ItemsModule(session)
    mod.start()
    return mod

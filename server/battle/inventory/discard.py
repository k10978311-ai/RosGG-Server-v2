"""Bag, weapon, armor, and attachment discard handlers (RO-079+).

Supports both legacy CellMethod test overrides (``BATTLE_DISCARD_MSGID``) and live
BattleGroundAvatar BaseMethods/CellMethods (``discardProp``, ``delFoldedItemBatch``,
``requestDiscardDtsGunComp``, ``discardGun``, ``discardColdWeapon``, ``discardSafetyGear``,
``discardPackage``).
"""

from __future__ import annotations

import os
import struct

import battle.wire as bf
import protocol.codecs.bwdefs as bwdefs
from battle import requests as reqs
import battle.inventory.items as items_mod

CELL_DISCARD_METHODS = frozenset(
    {
        "discardDtsProp",
        "discardProp",
        "discardGun",
        "discardColdWeapon",
        "discardSafetyGear",
        "discardPackage",
        "discardBombWeaponToNearby",
        "moveBombWeaponToPacakge",
        "requestDiscardDtsGunCompToNearby",
        "unloadCurGunAllComponents",
    }
)
BASE_DISCARD_METHODS = frozenset(
    {
        "discardProp",
        "delFoldedItemBatch",
        "requestDiscardDtsGunComp",
        "requestDelDtsBombBullet",
    }
)
AVATAR_ID = bf.AVATAR_ID


def _env_int(key, default):
    if key in os.environ:
        return int(os.environ[key])
    return int(default)


def parse_discard_args(args: bytes) -> tuple[int, int, bytes]:
    """``discardProp`` / ``discardDtsProp``: INT32 prop, INT32 count, then STRING or BLOB uuid."""
    data = bytes(args or b"")
    if len(data) < 8:
        return 0, 0, b""
    r = reqs.ArgReader(data)
    prop_id = r.i32()
    count = r.i32()
    uid_bytes = b""
    if r.remaining() <= 0:
        return int(prop_id), int(count), uid_bytes
    mark = r.i
    # Prefer STRING (live BaseMethod discardProp). Fall back to BLOB / raw remainder.
    try:
        text = r.string()
        if text:
            cleaned = text.replace("-", "")
            if len(cleaned) == 32:
                try:
                    uid_bytes = bytes.fromhex(cleaned)
                except ValueError:
                    uid_bytes = text.encode("utf-8", errors="replace")
            else:
                uid_bytes = text.encode("utf-8", errors="replace")
        return int(prop_id), int(count), uid_bytes
    except Exception:
        r.i = mark
    try:
        uid_bytes = r.blob()
    except Exception:
        uid_bytes = data[8:] if len(data) > 8 else b""
    return int(prop_id), int(count), uid_bytes


def _owned_count(package, prop_id: int) -> int:
    pid = int(prop_id)
    total = int(package.folded.get(pid, 0))
    ptype = bf.prop_type(pid)
    if ptype == "Gun":
        for slot in (1, 2):
            if int(package.gun_slots.get(slot, 0)) == pid:
                total += 1
    elif ptype == "bulletProofHelmet" and int(getattr(package, "helmet", 0)) == pid:
        total += 1
    elif ptype == "bulletProofVest" and int(getattr(package, "vest", 0)) == pid:
        total += 1
    elif ptype == "Package" and int(getattr(package, "backpack", 0)) == pid:
        total += 1
    elif ptype == "ColdWeapon" and int(getattr(package, "cold_weapon", 1301)) == pid and pid > 1301:
        total += 1
    return total


def _slot_for_prop(package, prop_id: int) -> int:
    pid = int(prop_id)
    for slot in (1, 2):
        if int(package.gun_slots.get(slot, 0)) == pid:
            return slot
    return 0


def encode_on_del_folded(prop_id: int, count: int) -> bytes:
    return bf.entity_method(
        AVATAR_ID,
        "BattleGroundAvatar",
        "onDelDtsFoldedItem",
        struct.pack("<ii", int(prop_id), int(count)),
    )


def encode_on_del_item(prop_id: int, uuid_bytes: bytes = b"") -> bytes:
    return bf.entity_method(
        AVATAR_ID,
        "BattleGroundAvatar",
        "onDelDtsItem",
        bf.i32(int(prop_id)) + bwdefs.blob(bytes(uuid_bytes)),
    )


def encode_on_discard_prop(_prop_eid: int, prop_id: int, count: int = 1) -> bytes:
    """Client callback on BattleGroundAvatar: onDiscardProp(INT32, INT32)."""
    return bf.entity_method(
        AVATAR_ID,
        "BattleGroundAvatar",
        "onDiscardProp",
        struct.pack("<ii", int(prop_id), int(count)),
    )


def _normalize_part(part: str) -> str:
    p = (part or "").strip()
    if p == "gunStock":
        return "gun_stock"
    return p


class DiscardModule:
    """Handles discarding bag stacks, weapons, armor, backpacks, and attachments."""

    def __init__(self, session):
        self.session = session

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_discard, self._on_discard)
        self.session.discard_module = self
        self.session._log("      [BATTLE] discard module started")

    def _override_msgid(self) -> int:
        return _env_int("BATTLE_DISCARD_MSGID", 0)

    def _parse_call(self, msgid, payload):
        override = self._override_msgid()
        if override > 0 and int(msgid) == override:
            raw = bytes(payload or b"")
            if len(raw) < 8:
                return None
            args = raw[4:]
            return reqs.CellCall(
                int(struct.unpack_from("<I", raw, 0)[0]),
                "BattleGroundAvatar",
                "discardDtsProp",
                args,
                False,
            )
        m = int(msgid)
        if reqs.MSGID_MIN <= m <= reqs.MSGID_MAX:
            call = reqs.decode(m, payload or b"", log=self.session._log)
            if call is not None and call.entity == "BattleGroundAvatar" and call.method in CELL_DISCARD_METHODS:
                return call
        elif reqs.BASE_MSGID_MIN <= m <= reqs.BASE_MSGID_MAX:
            call = reqs.decode_base(m, payload or b"", log=self.session._log)
            if call is not None and call.method in BASE_DISCARD_METHODS:
                return call
        return None

    def _is_discard(self, msgid, payload):
        return self._parse_call(msgid, payload) is not None

    def _package(self):
        return getattr(self.session, "match_package", None)

    def _props_mod(self):
        return getattr(self.session, "props_module", None)

    def _spawn_drop(self, props, prop_id: int, amount: int):
        eid, body = props.spawn_drop(int(prop_id), int(amount)) if hasattr(props, "spawn_drop") else (None, None)
        if eid is not None:
            return eid, body
        body = items_mod._drop_ground(self.session, props, prop_id, amount)
        eid = next(reversed(props.props))
        return eid, body

    def _clear_gun_slot(self, package, props, slot: int, bodies: list[bytes]) -> int:
        gid = int(package.gun_slots.get(slot, 0) or 0)
        package.gun_slots[slot] = 0
        if props is not None:
            props.gun_slots[slot] = 0
        player = getattr(self.session, "player", None)
        if player is not None:
            player.gun_slots[slot] = 0
        atts = package.gun_attachments.get(slot, {})
        for field in items_mod.ATTACHMENT_FIELDS:
            cid = int(atts.get(field, 0) or 0)
            if cid > 0:
                atts[field] = 0
                _eid, att_body = self._spawn_drop(props, cid, 1)
                if att_body:
                    bodies.append(att_body)
        mags = getattr(self.session, "weapon_mags", None)
        if isinstance(mags, list) and len(mags) >= 12 and mags[slot] > 0:
            mags[slot] = 0
            bodies.append(
                bf.update_property("BattleGroundAvatar", "dtsWeaponMagazineBullets", bf.dts_weapon_magazine_bullets(mags))
            )
        bodies.append(bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % slot, bf.weapon_item(0)))
        cur = getattr(self.session, "_equip_cur_slot", None)
        if cur == slot:
            equip = getattr(self.session, "equip_module", None)
            if equip is not None:
                equip._set_cur_slot(0)
            else:
                self.session._equip_cur_slot = 0
            bodies.append(bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(0)))
        bodies.append(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onDiscardGun"))
        return gid

    def _discard_prop_count(
        self,
        package,
        props,
        prop_id: int,
        count: int,
        *,
        uuid_bytes: bytes = b"",
    ) -> list[bytes]:
        if count <= 0:
            self.session._log("      [BATTLE] discard reject prop=%s count=%s (non-positive)" % (prop_id, count))
            return []
        owned = _owned_count(package, prop_id)
        if owned <= 0 or count > owned:
            self.session._log(
                "      [BATTLE] discard reject prop=%s count=%s owned=%s" % (prop_id, count, owned)
            )
            return []

        bodies: list[bytes] = []
        remaining = int(count)
        ptype = bf.prop_type(prop_id)
        player = getattr(self.session, "player", None)

        slot = _slot_for_prop(package, prop_id)
        if slot and ptype == "Gun" and remaining > 0:
            self._clear_gun_slot(package, props, slot, bodies)
            remaining -= 1
        elif ptype == "bulletProofHelmet" and int(getattr(package, "helmet", 0)) == prop_id and remaining > 0:
            package.helmet = 0
            package.helmet_durability = 0
            package.helmet_max_durability = 0
            package.helmet_reduction = 0.0
            if player is not None:
                player.equipment["helmet"] = None
            bodies.extend(
                [
                    bf.update_property("BattleGroundAvatar", "dtsHelmet", bf.i32(0)),
                    bf.update_property("BattleGroundAvatar", "bullletProofHelmet", bf.safety_gear_item(0, 0)),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onDiscardOldDtsSafetyGear"),
                ]
            )
            remaining -= 1
        elif ptype == "bulletProofVest" and int(getattr(package, "vest", 0)) == prop_id and remaining > 0:
            package.vest = 0
            package.vest_durability = 0
            package.vest_max_durability = 0
            package.vest_reduction = 0.0
            if player is not None:
                player.equipment["armor"] = None
            bodies.extend(
                [
                    bf.update_property("BattleGroundAvatar", "dtsVest", bf.i32(0)),
                    bf.update_property("BattleGroundAvatar", "bullletProofVest", bf.safety_gear_item(0, 0)),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onDiscardOldDtsSafetyGear"),
                ]
            )
            remaining -= 1
        elif ptype == "Package" and int(getattr(package, "backpack", 0)) == prop_id and remaining > 0:
            package.backpack = 0
            if player is not None:
                player.equipment["backpack"] = None
            bodies.append(bf.update_property("BattleGroundAvatar", "dtsPackage", bf.i32(0)))
            cap_body = items_mod.package_capacity_body(package)
            if cap_body:
                bodies.append(cap_body)
            bodies.append(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsPackage"))
            remaining -= 1
        elif ptype == "ColdWeapon" and int(getattr(package, "cold_weapon", 1301)) == prop_id and prop_id > 1301 and remaining > 0:
            package.cold_weapon = 1301
            if player is not None:
                player.equipment.pop("cold_weapon", None)
            bodies.extend(
                [
                    bf.update_property("BattleGroundAvatar", "dtsWeapon3", bf.i32(1301)),
                    bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onDiscardColdWeapon"),
                ]
            )
            remaining -= 1

        if remaining > 0:
            taken, del_bodies = items_mod.deduct_bag_item(
                self.session, package, prop_id, remaining, uuid_bytes=uuid_bytes or None
            )
            if taken != remaining:
                self.session._log("      [BATTLE] discard internal underflow prop=%s" % prop_id)
                return []
            bodies.extend(del_bodies)
            if ptype == "BombWeapon" and int(getattr(package, "bomb_weapon", 0)) == prop_id:
                if int(package.folded.get(prop_id, 0)) <= 0:
                    package.bomb_weapon = 0
                    bodies.append(bf.update_property("BattleGroundAvatar", "dtsWeapon4", bf.i32(0)))

        drop_eid, create_body = self._spawn_drop(props, prop_id, count)
        if create_body:
            bodies.insert(0, create_body)
        bodies.append(encode_on_discard_prop(drop_eid or 0, prop_id, count))
        self.session._log("      [BATTLE] discard prop=%s count=%s -> eid=%s" % (prop_id, count, drop_eid))
        return bodies

    def _on_discard(self, msgid, payload):
        package = self._package()
        props = self._props_mod()
        if package is None or props is None:
            self.session._log("      [BATTLE] discard reject (no package or props)")
            return b""
        call = self._parse_call(msgid, payload)
        if call is None:
            return b""

        bodies: list[bytes] = []
        method = call.method
        if method in ("discardDtsProp", "discardProp", "requestDelDtsBombBullet"):
            prop_id, count, uid_bytes = parse_discard_args(call.args)
            bodies = self._discard_prop_count(package, props, prop_id, count, uuid_bytes=uid_bytes)
        elif method == "delFoldedItemBatch":
            try:
                r = reqs.ArgReader(call.args)
                n = r.u32()
                for _ in range(min(n, 64)):
                    pid = r.i32()
                    cnt = r.i32()
                    bodies.extend(self._discard_prop_count(package, props, pid, cnt))
            except Exception:
                return b""
        elif method == "discardGun":
            slot = 1
            if len(call.args) >= 4:
                slot = struct.unpack_from("<i", call.args, 0)[0]
            gid = int(package.gun_slots.get(slot, 0) or 0)
            if gid > 0:
                bodies = self._discard_prop_count(package, props, gid, 1)
        elif method == "discardColdWeapon":
            cw = int(getattr(package, "cold_weapon", 1301) or 1301)
            if cw > 1301:
                bodies = self._discard_prop_count(package, props, cw, 1)
        elif method == "discardPackage":
            bp = int(getattr(package, "backpack", 0) or 0)
            if bp > 0:
                bodies = self._discard_prop_count(package, props, bp, 1)
        elif method == "discardSafetyGear":
            gear = ""
            if call.args:
                try:
                    gear = reqs.ArgReader(call.args).string().lower()
                except Exception:
                    gear = ""
            if "helmet" in gear and package.helmet > 0:
                bodies = self._discard_prop_count(package, props, package.helmet, 1)
            elif package.vest > 0:
                bodies = self._discard_prop_count(package, props, package.vest, 1)
            elif package.helmet > 0:
                bodies = self._discard_prop_count(package, props, package.helmet, 1)
        elif method in ("discardBombWeaponToNearby", "moveBombWeaponToPacakge"):
            bw = int(getattr(package, "bomb_weapon", 0) or 0)
            if bw > 0:
                if method == "discardBombWeaponToNearby":
                    bodies = self._discard_prop_count(package, props, bw, 1)
                else:
                    package.bomb_weapon = 0
                    bodies = [bf.update_property("BattleGroundAvatar", "dtsWeapon4", bf.i32(0))]
        elif method in ("requestDiscardDtsGunComp", "requestDiscardDtsGunCompToNearby", "unloadCurGunAllComponents"):
            bodies = self._discard_gun_comp(package, props, method, call.args)

        for body in bodies:
            self.session.enqueue(body)
        return b""

    def _discard_gun_comp(self, package, props, method: str, args: bytes) -> list[bytes]:
        r = reqs.ArgReader(args)
        try:
            if method == "unloadCurGunAllComponents":
                _slot_str = r.string() if r.remaining() > 0 else "1"
                slot = int(_slot_str) if _slot_str.isdigit() else int(getattr(self.session, "_equip_cur_slot", 1) or 1)
                to_pkg = True
                fields = list(items_mod.ATTACHMENT_FIELDS)
            else:
                s1 = r.string()
                s2 = r.string()
                to_pkg = (r.i32() != 0) if (method == "requestDiscardDtsGunComp" and r.remaining() >= 4) else False
                if s1.isdigit():
                    slot = int(s1)
                    raw_part = s2
                elif s2.isdigit():
                    slot = int(s2)
                    raw_part = s1
                else:
                    slot = int(getattr(self.session, "_equip_cur_slot", 1) or 1)
                    raw_part = s2 or s1
                field = _normalize_part(raw_part)
                fields = [field] if field in items_mod.ATTACHMENT_FIELDS else []
        except Exception:
            return []

        if slot not in (1, 2):
            return []
        atts = package.gun_attachments.get(slot, {})
        bodies: list[bytes] = []
        for field in fields:
            cid = int(atts.get(field, 0) or 0)
            if cid <= 0:
                continue
            atts[field] = 0
            if to_pkg and package.room_in_stack(cid) > 0:
                _added, add_bodies = items_mod.grant_bag_item(self.session, package, cid, 1)
                bodies.extend(add_bodies)
            else:
                _eid, drop_body = self._spawn_drop(props, cid, 1)
                if drop_body:
                    bodies.append(drop_body)
            bodies.append(
                bf.entity_method(
                    AVATAR_ID,
                    "BattleGroundAvatar",
                    "onDiscardDtsGunComp",
                    bwdefs.blob(str(slot).encode("utf-8")) + bwdefs.blob(field.encode("utf-8")) + bf.i32(cid),
                )
            )
        if bodies:
            bodies.append(
                bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % slot, package.weapon_item_bytes(slot))
            )
        return bodies


def register(session):
    mod = DiscardModule(session)
    mod.start()
    return mod

"""Weapon slots, swap, melee/throwable switch, and attachment wearing (RO-084+)."""

from __future__ import annotations

import pickle
import struct

import battle.wire as bf
import protocol.codecs.bwdefs as bwdefs
from battle import requests as reqs
import battle.inventory.items as items_mod

CHANGE_WEAPON = "changeDtsWeapon"
EXCHANGE_LONG_GUN = "exchangeLongGun"
EXCHANGE_GUN_COMP = "exchangeGunComponent"
WEAR_GUN_COMP = "wearDtsGunComp"
USE_BOMB_BULLET = "requestUseDtsBombBullet"
SYNC_OPERATE = "syncDtsWeaponOperate"
WEAR_SLOT_BOMB = "wearSlotBombWeapon"
AVATAR_ID = bf.AVATAR_ID


def parse_change_weapon(args: bytes) -> tuple[int, bool]:
    data = bytes(args or b"")
    if len(data) < 4:
        return 0, True
    slot = int(struct.unpack_from("<i", data, 0)[0])
    flag = True
    if len(data) >= 5:
        flag = data[4] != 0
    return slot, flag


class EquipModule:
    """Owns weapon slot switching (0..5), long-gun swap, and gun attachments."""

    def __init__(self, session):
        self.session = session
        self.current_slot = 0

    def start(self):
        if self.session.closed:
            return
        self.session.on_inbound(self._is_equip_call, self._on_equip_call)
        self.session.equip_module = self
        self.session._equip_cur_slot = 0
        self.session._log("      [BATTLE] equip module started")

    def _package(self):
        return getattr(self.session, "match_package", None)

    def _decode(self, msgid, payload):
        m = int(msgid)
        if reqs.MSGID_MIN <= m <= reqs.MSGID_MAX:
            call = reqs.decode(m, payload or b"", log=self.session._log)
            if call is not None and call.entity == "BattleGroundAvatar" and call.method in (
                CHANGE_WEAPON,
                EXCHANGE_LONG_GUN,
                EXCHANGE_GUN_COMP,
                SYNC_OPERATE,
                WEAR_SLOT_BOMB,
            ):
                return call
        elif reqs.BASE_MSGID_MIN <= m <= reqs.BASE_MSGID_MAX:
            call = reqs.decode_base(m, payload or b"", log=self.session._log)
            if call is not None and call.method in (WEAR_GUN_COMP, USE_BOMB_BULLET):
                return call
        return None

    def _is_equip_call(self, msgid, payload):
        return self._decode(msgid, payload) is not None

    def _set_cur_slot(self, slot: int) -> None:
        self.current_slot = int(slot)
        self.session._equip_cur_slot = int(slot)
        player = getattr(self.session, "player", None)
        if player is not None:
            player.active_weapon_slot = int(slot)

    def _wear_slot(self, slot: int) -> list[bytes]:
        package = self._package()
        if package is None:
            self.session._log("      [BATTLE] equip reject (no package)")
            return []
        if slot in (1, 2):
            wid = int(package.gun_slots.get(slot, 0))
            if wid <= 0 or bf.prop_type(wid) != "Gun":
                self.session._log("      [BATTLE] equip reject slot=%s wid=%s" % (slot, wid))
                return []
            self._set_cur_slot(slot)
            return [
                bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % slot, package.weapon_item_bytes(slot)),
                bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(slot)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(slot)),
            ]
        if slot == 3:
            cold_id = int(getattr(package, "cold_weapon", 1301) or 1301)
            self._set_cur_slot(3)
            return [
                bf.update_property("BattleGroundAvatar", "dtsWeapon3", bf.i32(cold_id)),
                bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(3)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(3)),
            ]
        if slot == 4:
            bomb_id = int(getattr(package, "bomb_weapon", 0) or 0)
            if bomb_id <= 0:
                bomb_id = next(
                    (pid for pid, cnt in package.folded.items() if cnt > 0 and bf.prop_type(pid) == "BombWeapon"),
                    0,
                )
                package.bomb_weapon = bomb_id
            if bomb_id <= 0 or int(package.folded.get(bomb_id, 0)) <= 0:
                self.session._log("      [BATTLE] equip reject empty throwable slot=4")
                return []
            self._set_cur_slot(4)
            return [
                bf.update_property("BattleGroundAvatar", "dtsWeapon4", bf.i32(bomb_id)),
                bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(4)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(4)),
            ]
        if slot == 5:
            self._set_cur_slot(5)
            return [
                bf.update_property("BattleGroundAvatar", "dtsWeapon5", bf.i32(1301)),
                bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(5)),
                bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onWearDtsWeapon", bf.i32(5)),
            ]
        return []

    def _on_equip_call(self, msgid, payload):
        call = self._decode(msgid, payload)
        if call is None:
            return b""
        if call.method == CHANGE_WEAPON:
            return self._handle_change_weapon(call.args)
        if call.method == EXCHANGE_LONG_GUN:
            return self._handle_exchange_long_gun()
        if call.method == WEAR_GUN_COMP:
            return self._handle_wear_gun_comp(call.args)
        if call.method == EXCHANGE_GUN_COMP:
            return self._handle_exchange_gun_comp(call.args)
        if call.method == USE_BOMB_BULLET:
            return self._handle_use_bomb_bullet(call.args)
        if call.method == SYNC_OPERATE:
            return self._handle_operate(call.args)
        if call.method == WEAR_SLOT_BOMB:
            return self._handle_wear_slot_bomb(call.args)
        return b""

    def _handle_change_weapon(self, args: bytes) -> bytes:
        slot, _flag = parse_change_weapon(args)
        if slot == 0:
            self._set_cur_slot(0)
            self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(0)))
            self.session._log("      [BATTLE] equip unequip -> fist")
            return b""
        if slot not in (1, 2, 3, 4, 5):
            self.session._log("      [BATTLE] equip reject slot=%s" % slot)
            return b""
        bodies = self._wear_slot(slot)
        for body in bodies:
            self.session.enqueue(body)
        if bodies:
            self.session._log("      [BATTLE] equip wear slot=%s" % slot)
        return b""

    def _handle_exchange_long_gun(self) -> bytes:
        package = self._package()
        if package is None:
            return b""
        package.gun_slots[1], package.gun_slots[2] = package.gun_slots.get(2, 0), package.gun_slots.get(1, 0)
        package.gun_attachments[1], package.gun_attachments[2] = (
            package.gun_attachments.get(2, items_mod._blank_attachments()),
            package.gun_attachments.get(1, items_mod._blank_attachments()),
        )
        mags = getattr(self.session, "weapon_mags", None)
        if isinstance(mags, list) and len(mags) >= 12:
            mags[1], mags[2] = mags[2], mags[1]
            self.session.enqueue(
                bf.update_property("BattleGroundAvatar", "dtsWeaponMagazineBullets", bf.dts_weapon_magazine_bullets(mags))
            )
        player = getattr(self.session, "player", None)
        if player is not None:
            player.gun_slots[1] = package.gun_slots[1]
            player.gun_slots[2] = package.gun_slots[2]
        for s in (1, 2):
            self.session.enqueue(
                bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % s, package.weapon_item_bytes(s))
            )
        if self.current_slot == 1 and package.gun_slots[2]:
            self._set_cur_slot(2)
            self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(2)))
        elif self.current_slot == 2 and package.gun_slots[1]:
            self._set_cur_slot(1)
            self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsCurWeapon", bf.i32(1)))
        self.session.enqueue(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onExchangeLongGun"))
        self.session._log("      [BATTLE] equip exchangeLongGun slots=(%s,%s)" % (package.gun_slots[1], package.gun_slots[2]))
        return b""

    def _handle_wear_gun_comp(self, args: bytes) -> bytes:
        package = self._package()
        if package is None:
            return b""
        try:
            r = reqs.ArgReader(args)
            a = r.i32()
            b = r.i32() if r.remaining() >= 4 else 0
        except Exception:
            return b""
        if a >= 100:
            comp_id, raw_slot = a, b
        elif b >= 100:
            comp_id, raw_slot = b, a
        else:
            return b""
        if bf.prop_type(comp_id) not in items_mod.ATTACHMENT_TYPES:
            return b""
        if int(package.folded.get(comp_id, 0)) <= 0:
            self.session._log("      [BATTLE] equip wearDtsGunComp not owned comp=%s" % comp_id)
            return b""
        if raw_slot in (1, 2) and package.gun_slots.get(raw_slot, 0) > 0:
            slot = raw_slot
        elif self.current_slot in (1, 2) and package.gun_slots.get(self.current_slot, 0) > 0:
            slot = self.current_slot
        else:
            slot = next((s for s in (1, 2) if package.gun_slots.get(s, 0) > 0), 0)
        if slot not in (1, 2):
            return b""

        field = bf.gun_comp_field(comp_id)
        atts = package.gun_attachments.setdefault(slot, items_mod._blank_attachments())
        old_comp = int(atts.get(field, 0) or 0)
        bodies: list[bytes] = []
        _taken, del_bodies = items_mod.deduct_bag_item(self.session, package, comp_id, 1)
        bodies.extend(del_bodies)
        if old_comp > 0:
            _added, add_bodies = items_mod.grant_bag_item(self.session, package, old_comp, 1)
            bodies.extend(add_bodies)
        atts[field] = int(comp_id)
        bodies.append(bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % slot, package.weapon_item_bytes(slot)))
        bodies.append(bf.encode_on_wear_gun_comp(slot, comp_id, items_mod.FIELD_CODES.get(field, 0)))
        for body in bodies:
            self.session.enqueue(body)
        self.session._log("      [BATTLE] equip wearDtsGunComp slot=%s %s=%s" % (slot, field, comp_id))
        return b""

    def _handle_exchange_gun_comp(self, args: bytes) -> bytes:
        package = self._package()
        if package is None:
            return b""
        try:
            r = reqs.ArgReader(args)
            src_slot = r.i32()
            dst_slot = r.i32()
            part = r.string()
        except Exception:
            return b""
        if src_slot not in (1, 2) or dst_slot not in (1, 2) or src_slot == dst_slot:
            return b""
        field = "gun_stock" if part == "gunStock" else part
        if field not in items_mod.ATTACHMENT_FIELDS:
            return b""
        a1 = package.gun_attachments.setdefault(src_slot, items_mod._blank_attachments())
        a2 = package.gun_attachments.setdefault(dst_slot, items_mod._blank_attachments())
        c1, c2 = int(a1.get(field, 0)), int(a2.get(field, 0))
        a1[field], a2[field] = c2, c1
        self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % src_slot, package.weapon_item_bytes(src_slot)))
        self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsWeapon%d" % dst_slot, package.weapon_item_bytes(dst_slot)))
        reply_args = (
            struct.pack("<iBiB", src_slot, 1 if c2 else 0, c2, 1 if c1 else 0)
            + struct.pack("<ii", dst_slot, c1)
        )
        # Match exact signature: (INT32, BOOL, INT32, INT32, BOOL, INT32, STRING)
        exact_args = (
            bf.i32(src_slot)
            + bytes([1 if c1 else 0])
            + bf.i32(c1)
            + bf.i32(dst_slot)
            + bytes([1 if c2 else 0])
            + bf.i32(c2)
            + bwdefs.blob(part.encode("utf-8"))
        )
        del reply_args
        self.session.enqueue(bf.entity_method(AVATAR_ID, "BattleGroundAvatar", "onExchangeGunComponent", exact_args))
        return b""

    def _handle_use_bomb_bullet(self, args: bytes) -> bytes:
        package = self._package()
        if package is None:
            return b""
        try:
            r = reqs.ArgReader(args)
            prop_id = r.i32()
        except Exception:
            return b""
        if bf.prop_type(prop_id) != "BombWeapon" or int(package.folded.get(prop_id, 0)) <= 0:
            return b""
        package.bomb_weapon = prop_id
        for body in self._wear_slot(4):
            self.session.enqueue(body)
        return b""

    def _operate_table(self) -> dict:
        table = getattr(self.session, "weapon_operate", None)
        if not isinstance(table, dict):
            table = {}
            self.session.weapon_operate = table
        return table

    def _push_operate(self) -> None:
        blob = bwdefs.blob(pickle.dumps({int(k): int(v) for k, v in self._operate_table().items()}, protocol=2))
        self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsWeaponOperateTypes", blob))

    def _handle_operate(self, args: bytes) -> bytes:
        """syncDtsWeaponOperate(INT32 key, INT32 mode). key is the gun id or the weapon slot.

        Mode is whatever the client sent (0 single, 1 auto, 2 burst on this build). The HUD
        reads dtsWeaponOperateTypes; without this reply the fire-mode button does nothing.
        """
        if len(args) < 8:
            return b""
        key, mode = struct.unpack_from("<ii", args)
        self._operate_table()[int(key)] = int(mode)
        self._push_operate()
        self.session._log("      [BATTLE] fire mode key=%s mode=%s" % (key, mode))
        return b""

    def _handle_wear_slot_bomb(self, args: bytes) -> bytes:
        """Put a throwable into the grenade slot (or back into the bag when the slot is cleared)."""
        package = self._package()
        if package is None or len(args) < 8:
            return b""
        slot, prop_id = struct.unpack_from("<ii", args)
        if int(slot) != 4:
            return b""
        if int(prop_id) <= 0:
            package.bomb_weapon = 0
            self.session.enqueue(bf.update_property("BattleGroundAvatar", "dtsWeapon4", bf.i32(0)))
            self.session._log("      [BATTLE] bomb slot cleared")
            return b""
        if bf.prop_type(int(prop_id)) != "BombWeapon" or int(package.folded.get(int(prop_id), 0)) <= 0:
            self.session._log("      [BATTLE] bomb slot reject prop=%s" % prop_id)
            return b""
        package.bomb_weapon = int(prop_id)
        for body in self._wear_slot(4):
            self.session.enqueue(body)
        self.session._log("      [BATTLE] bomb slot wear prop=%s" % prop_id)
        return b""


def register(session):
    mod = EquipModule(session)
    mod.start()
    return mod

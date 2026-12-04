"""Weapon reload: cell ``reload`` / ``reloadSucceed`` -> mag fill + bag ammo deduct.

Client mags start empty. Bag ammo alone shows as ``0/N`` until the server answers with
``onReloadDtsWeaponBullet`` / ``initGunWithBullet`` and ``dtsWeaponMagazineBullets``.
"""

from __future__ import annotations

import battle.wire as bf
from battle import requests as reqs

RELOAD_METHODS = frozenset({"reload", "reloadSucceed"})
AVATAR_ID = bf.AVATAR_ID


def _mags(session) -> list:
    mags = getattr(session, "weapon_mags", None)
    if not isinstance(mags, list) or len(mags) < 12:
        mags = [0] * 12
        session.weapon_mags = mags
    return mags


def _package(session):
    return getattr(session, "match_package", None)


def _current_slot(session) -> int:
    equip = getattr(session, "equip_module", None)
    if equip is not None and int(getattr(equip, "current_slot", 0) or 0) in (1, 2):
        return int(equip.current_slot)
    slot = int(getattr(session, "_equip_cur_slot", 0) or 0)
    if slot in (1, 2):
        return slot
    package = _package(session)
    if package is None:
        return 0
    for s in (1, 2):
        if int(package.gun_slots.get(s, 0) or 0) > 0:
            return s
    return 0


def _deduct_ammo(session, package, ammo_id: int, count: int) -> list:
    """Remove rounds from MatchPackage (+ player mirror) and build bag sync bodies."""
    import battle.inventory.items as items_mod

    _taken, bodies = items_mod.deduct_bag_item(session, package, int(ammo_id), int(count))
    return bodies


def apply_reload(session, *, slot=None, auto=False) -> list:
    """Fill mag for ``slot`` from matching bag ammo. Returns Mercury bodies (may be empty)."""
    package = _package(session)
    if package is None:
        return []
    slot = int(slot or _current_slot(session) or 0)
    if slot not in (1, 2):
        return []
    gun_id = int(package.gun_slots.get(slot, 0) or 0)
    if gun_id <= 0 or bf.prop_type(gun_id) != "Gun":
        return []
    ammo_id = bf.GUN_AMMO.get(gun_id)
    if not ammo_id:
        return []
    mags = _mags(session)
    cap = bf.gun_mag_size(gun_id)
    cur = max(0, int(mags[slot]))
    need = max(0, cap - cur)
    if need <= 0:
        return []
    have = int(package.folded.get(int(ammo_id), 0))
    load = min(need, have)
    if load <= 0:
        return []
    bodies = _deduct_ammo(session, package, int(ammo_id), load)
    mags[slot] = cur + load
    session.weapon_mags = mags
    bodies.append(bf.update_property("BattleGroundAvatar", "dtsWeaponMagazineBullets", bf.dts_weapon_magazine_bullets(mags)))
    bodies.append(bf.encode_fill_gun_bullet(gun_id, ammo_id, load))
    if not auto:
        bodies.append(bf.encode_on_reload_bullet(ammo_id, load))
    session._reload_last = (int(ammo_id), int(load), int(gun_id))
    now = getattr(session, "_now", None)
    session._reload_last_at = float(now()) if callable(now) else __import__("time").time()
    return bodies


class ReloadModule:
    def __init__(self, session):
        self.session = session

    def start(self):
        if self.session.closed:
            return
        _mags(self.session)
        self.session.on_inbound(self._is_reload, self._on_reload)
        self.session.reload_module = self
        self.session._log("      [BATTLE] reload module started")

    def _is_reload(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        return call is not None and call.entity == "BattleGroundAvatar" and call.method in RELOAD_METHODS

    def _on_reload(self, msgid, payload):
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        if call is None or call.method not in RELOAD_METHODS:
            return b""
        if call.method == "reloadSucceed":
            return self._active_reload()
        bodies = apply_reload(self.session, auto=False)
        if not bodies:
            slot = _current_slot(self.session)
            package = _package(self.session)
            gun = int(package.gun_slots.get(slot, 0) or 0) if package and slot else 0
            ammo = bf.GUN_AMMO.get(gun) if gun else None
            have = int(package.folded.get(int(ammo), 0)) if package and ammo else 0
            self.session._log(
                "      [BATTLE] reload reject slot=%s gun=%s ammo=%s bag=%s"
                % (slot, gun, ammo, have)
            )
            return b""
        for body in bodies:
            self.session.enqueue(body)
        slot = _current_slot(self.session)
        self.session._log(
            "      [BATTLE] reload ok slot=%s mag=%s"
            % (slot, _mags(self.session)[slot] if slot else 0)
        )
        return b""

    def _active_reload(self):
        """reloadSucceed is the timed tap. Fill now if the mag is still empty; otherwise
        repeat the completion call so the reload bar finishes without spending ammo twice."""
        bodies = apply_reload(self.session, auto=False)
        if not bodies:
            last = getattr(self.session, "_reload_last", None)
            stamp = float(getattr(self.session, "_reload_last_at", 0.0) or 0.0)
            now_fn = getattr(self.session, "_now", None)
            now = float(now_fn()) if callable(now_fn) else __import__("time").time()
            if last and now - stamp <= 3.0:
                ammo_id, load, gun_id = last
                bodies = [
                    bf.encode_fill_gun_bullet(gun_id, ammo_id, load),
                    bf.encode_on_reload_bullet(ammo_id, load),
                ]
        if not bodies:
            self.session._log("      [BATTLE] active reload reject (no ammo or mag already settled)")
            return b""
        for body in bodies:
            self.session.enqueue(body)
        slot = _current_slot(self.session)
        self.session._log(
            "      [BATTLE] active reload ok slot=%s mag=%s"
            % (slot, _mags(self.session)[slot] if slot else 0)
        )
        return b""


def register(session):
    mod = ReloadModule(session)
    mod.start()
    return mod

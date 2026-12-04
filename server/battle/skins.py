"""Match-play appearance helpers: gun / vehicle / item (bgprop) skins from hall outfit.

Client applies skins from BattleGroundAvatar appearance lists
(``dtsWeaponAppearanceList``, ``dtsVehicleAppearanceList``,
``dtsBattlegroundPropAppearanceList``) plus cloth/equip slots. Slot rules live in
``extract/appearance_slots.json`` (kind, base id, gender).
"""

from __future__ import annotations

import json

from core.paths import EXTRACT_DIR

EXTRACT = EXTRACT_DIR
_SLOTS = None


def _slots():
    global _SLOTS
    if _SLOTS is None:
        path = EXTRACT / "appearance_slots.json"
        raw = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        _SLOTS = {str(k): v for k, v in (raw.get("items") or {}).items()}
    return _SLOTS


def appearance_slot(prop_id):
    """Return ``[kind, base, gender]`` or None."""
    return _slots().get(str(int(prop_id)))


def list_ids(outfit, kind):
    """Equipped skin ids for ``kind`` (weapon / vehicle / bgprop / wear / body)."""
    if outfit is None:
        return []
    return [int(i) for i in (getattr(outfit, kind, None) or []) if int(i)]


def vehicle_character_type(outfit, default=1):
    """``characterType`` for LandCar from the first equipped / hall vehicle skin."""
    for pid in list_ids(outfit, "vehicle") or list(getattr(outfit, "hall_vehicle", None) or []):
        rule = appearance_slot(pid)
        if rule and rule[0] == "vehicle":
            try:
                return int(rule[1])
            except (TypeError, ValueError):
                continue
    return int(default)


def weapon_skins_for_gun(outfit, gun_id):
    """Weapon appearance ids whose slot base matches ``gun_id`` (hall gun id)."""
    want = int(gun_id)
    out = []
    for pid in list_ids(outfit, "weapon"):
        rule = appearance_slot(pid)
        if not rule or rule[0] != "weapon":
            continue
        try:
            if int(rule[1]) == want:
                out.append(int(pid))
        except (TypeError, ValueError):
            continue
    return out


def bgprop_skins_for_base(outfit, base_prop_id):
    """Item skins (helmet/vest/pack/…) whose slot overlaps battle prop ``base_prop_id``."""
    want = str(int(base_prop_id))
    out = []
    for pid in list_ids(outfit, "bgprop"):
        rule = appearance_slot(pid)
        if not rule or rule[0] != "bgprop":
            continue
        bases = {b.strip() for b in str(rule[1]).split(",") if b.strip()}
        if want in bases:
            out.append(int(pid))
    return out


def match_skin_payload(outfit):
    """Dict of appearance-list prop name -> list of ids for avatar create / tests."""
    if outfit is None:
        return {}
    mapping = (
        ("body", "dtsBodyAppearanceList"),
        ("wear", "dtsWearableAppearanceList"),
        ("weapon", "dtsWeaponAppearanceList"),
        ("vehicle", "dtsVehicleAppearanceList"),
        ("bgprop", "dtsBattlegroundPropAppearanceList"),
    )
    out = {}
    for kind, prop in mapping:
        ids = list_ids(outfit, kind)
        if ids:
            out[prop] = ids
    aircraft = int(getattr(outfit, "aircraft", 0) or 0)
    if aircraft:
        out["dtsShowAircraftAppearanceID"] = aircraft
    return out

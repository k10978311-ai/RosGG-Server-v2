"""Hall-prop appearance types and Depot slot / suit tables."""
import json
import os

from ._paths import _EXTRACT

_types = None
_slots = None


def appearance_type(pid):
    """Hall prop type name of `pid` (extract/hall_props.json by_type), or None."""
    global _types
    if _types is None:
        with open(os.path.join(_EXTRACT, "hall_props.json"), encoding="utf-8") as f:
            _types = {i: t for t, ids in json.load(f)["by_type"].items() for i in ids}
    return _types.get(int(pid))


def _slot_table():
    global _slots
    if _slots is None:
        with open(os.path.join(_EXTRACT, "appearance_slots.json"), encoding="utf-8") as f:
            raw = json.load(f)
        _slots = {"items": {int(k): (v[0], v[1], int(v[2] or 0)) for k, v in raw["items"].items()},
                  "suits": {int(k): v for k, v in raw["suits"].items()}}
    return _slots


def appearance_slot(pid):
    """(list "body"/"wear"/"weapon"/"vehicle"/"theme", slot key, gender 0/1/2) or None."""
    return _slot_table()["items"].get(int(pid))


def appearance_suit(sid):
    """{"name", "gender", "items"} of a clothes suit (SET page), or None."""
    return _slot_table()["suits"].get(int(sid))

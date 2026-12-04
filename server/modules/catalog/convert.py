"""Depot > Convert repeats (iItemConvert on Athlete)."""
import json
import os

from ._paths import _EXTRACT, _SERVER
from .constants import CLOTHING_CHIPS, COLOUR_DIAMOND, CONVERT_APPEARANCE_CLASSIFY
from .slots import appearance_slot

# Classify id 1907 is what the client sends for appearance duplicate conversion
# (logs: queryAvailableConvertItem args=73070000 -> LE i32 1907).
_CONVERT_QUALITY = None
_DECOMPOSE = None
_CONVERT_REWARD = {
    2: [(CLOTHING_CHIPS, 50)],
    3: [(CLOTHING_CHIPS, 100)],
    4: [(CLOTHING_CHIPS, 250)],
    5: [(CLOTHING_CHIPS, 250), (COLOUR_DIAMOND, 1)],
}


def _convert_quality_table():
    global _CONVERT_QUALITY
    if _CONVERT_QUALITY is None:
        lobby = os.path.join(os.path.dirname(_SERVER), "..", "..", "data", "reference", "original_lobby.json")
        if os.path.isfile(lobby):
            with open(lobby, encoding="utf-8") as f:
                data = json.load(f)
            _CONVERT_QUALITY = {int(row["id"]): int(row.get("quality") or 0) for row in data.get("items", [])}
        else:
            _CONVERT_QUALITY = {}
    return _CONVERT_QUALITY


def hallprop_quality(pid):
    """Lobby item quality (2 uncommon .. 5 legendary) for shard rewards."""
    return int(_convert_quality_table().get(int(pid), 3))


def convert_currency_rewards(quality):
    """Fallback shard grants by item quality, used when the client table has no row."""
    return list(_CONVERT_REWARD.get(int(quality) or 3, [(CLOTHING_CHIPS, 100)]))


def decompose_reward(pid):
    """(currency id, shards per extra copy) from the client hall-prop table, or None.

    The Convert dialog shows DECOMPOSE_TYPE and DECOMPOSE_NUM. Legendary outfits
    pay honor chips (10); blue clothing pays clothing chips (4).
    """
    global _DECOMPOSE
    if _DECOMPOSE is None:
        path = os.path.join(_EXTRACT, "decompose_rewards.json")
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        _DECOMPOSE = {int(k): (int(v[0]), int(v[1])) for k, v in raw.items()}
    return _DECOMPOSE.get(int(pid))


def convert_rewards(pid):
    """Per extra copy: the client decompose row, or the quality fallback."""
    row = decompose_reward(pid)
    if row and row[1] > 0:
        return [(int(row[0]), int(row[1]))]
    return convert_currency_rewards(hallprop_quality(pid))


def convert_entry(pid, owned_count):
    """One row in classifiedAvailableConvertItem[classify][convertItemID]."""
    repeats = max(int(owned_count) - 1, 0)
    if repeats <= 0:
        return None
    quality = hallprop_quality(pid)
    return {
        "CONVERT_ITEM_ID": int(pid),
        "PROP_ID": int(pid),
        "QUALITY": quality,
        "CAN_CONVERT_TIMES": repeats,
        "CURRENCY_ITEM_LIST": [{"id": cid, "num": amount} for cid, amount in convert_rewards(pid)],
    }


def build_classified_convert_catalog(counts, classify=CONVERT_APPEARANCE_CLASSIFY):
    """Duplicates the client can turn into shards: one kept copy, the rest convertible."""
    bucket = {}
    for pid, n in counts.items():
        if not appearance_slot(pid):
            continue
        if hallprop_quality(pid) < 2:
            continue
        row = convert_entry(pid, n)
        if row:
            bucket[int(pid)] = row
    return {int(classify): bucket}


def plan_decompose(ids, counts):
    """Turn extra copies into shards. One copy of each appearance is kept.

    ``ids`` is the list the Convert button sent. Returns
    ``(consumes, grants)`` where consumes is ``[(prop id, copies removed)]``
    and grants is ``{currency id: shards gained}``.
    """
    consumes = []
    grants = {}
    seen = set()
    for raw in ids or []:
        pid = int(raw)
        if pid in seen:
            continue
        seen.add(pid)
        if decompose_reward(pid) is None and not appearance_slot(pid):
            continue
        repeats = max(int(counts.get(pid, 0) or 0) - 1, 0)
        if repeats <= 0:
            continue
        for cid, each in convert_rewards(pid):
            grants[int(cid)] = grants.get(int(cid), 0) + int(each) * repeats
        consumes.append((pid, repeats))
    return consumes, grants


def plan_item_convert(convert_id, times, counts, used_times):
    """Validate convertItem(convertItemID, times). used_times: prior conversions for this id."""
    convert_id, times = int(convert_id), max(int(times), 0)
    if times <= 0:
        return {"ok": False, "reason": "times"}
    owned = int(counts.get(convert_id, 0) or 0)
    repeats = max(owned - 1, 0)
    if repeats <= 0:
        return {"ok": False, "reason": "none"}
    if times > repeats:
        return {"ok": False, "reason": "times"}
    entry = convert_entry(convert_id, owned)
    if not entry:
        return {"ok": False, "reason": "none"}
    grants = []
    for row in entry["CURRENCY_ITEM_LIST"]:
        cid, each = int(row["id"]), int(row["num"])
        grants.append((cid, each * times))
    return {
        "ok": True,
        "prop_id": convert_id,
        "times": times,
        "consume": (convert_id, times),
        "grants": grants,
        "used_times": int(used_times or 0) + times,
    }

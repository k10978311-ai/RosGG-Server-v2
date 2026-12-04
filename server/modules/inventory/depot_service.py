"""Depot / appearance package helpers for Athlete login stream."""

from __future__ import annotations

from typing import Iterable

from modules.economy.transaction import item_counts

from .item_catalog import login_seed_cap
from .item_grant import capped_owned_pairs

# Depot tabs that must be checked and listed: character, clothes, VIP avatar
# (head), avatar frame, gun skin, aircraft skin.
DEPOT_LIST_TYPES = frozenset({
    "BobyAppearanceType",
    "WearableApperanceType",
    "HeadAppearanceType",
    "HeadFrameAppearanceType",
    "WeaponAppearanceType",
    "ShowAircraftAppearanceType",
})


def owned_pairs_from_state(items: Iterable) -> list:
    return list(item_counts(items).items())


def is_depot_list_item(pid) -> bool:
    from modules.catalog.slots import appearance_type

    return appearance_type(pid) in DEPOT_LIST_TYPES


def login_appearance_seed(items: Iterable, max_seed: int | None = None) -> list:
    """Owned rows safe to put in dtsAppearancePackage at createBasePlayer.

    Character, clothes, VIP avatar, frame, gun skin and aircraft skin rows
    come first, so the 128-row cap does not drop those lists.
    """
    pairs = owned_pairs_from_state(items)
    cap = login_seed_cap() if max_seed is None else max(0, int(max_seed))
    listed = [pair for pair in pairs if is_depot_list_item(pair[0])]
    rest = [pair for pair in pairs if not is_depot_list_item(pair[0])]
    return capped_owned_pairs(listed + rest, max_seed=cap)

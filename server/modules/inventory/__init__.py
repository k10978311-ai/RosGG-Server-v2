"""Depot / appearance inventory helpers."""

from .depot_service import login_appearance_seed, owned_pairs_from_state
from lobby.hero_rules import (
    FEMALE_HERO,
    GENDER_HERO,
    HERO_GENDER,
    LEGACY_HERO,
    MALE_HERO,
    hero_gender,
    normalize_hero,
)
from .item_catalog import all_appearance_ids, login_seed_cap
from .item_grant import capped_owned_pairs, grant_batch_size

__all__ = [
    "all_appearance_ids", "login_seed_cap",
    "capped_owned_pairs", "grant_batch_size",
    "owned_pairs_from_state", "login_appearance_seed",
    "MALE_HERO", "FEMALE_HERO", "HERO_GENDER", "GENDER_HERO", "LEGACY_HERO",
    "normalize_hero", "hero_gender",
]

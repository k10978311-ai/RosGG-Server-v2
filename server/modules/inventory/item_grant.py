"""Safe appearance grants — never dump thousands of skins in one package."""

from __future__ import annotations

import os
from typing import Iterable

from .item_catalog import login_seed_cap

DEFAULT_GRANT_BATCH = 32


def capped_owned_pairs(owned: list, max_seed: int | None = None) -> list:
    """Trim owned [(prop_id, count), ...] for login package encoding."""
    cap = login_seed_cap() if max_seed is None else max(0, int(max_seed))
    if len(owned) > cap:
        print(f"[!] appearance package capped {len(owned)} -> {cap} "
              f"(set APPEARANCE_LOGIN_SEED / shrink account items)")
    return owned[:cap]


def normalize_prop_ids(props: Iterable) -> list[int]:
    return [int(p) for p in props]


def grant_batch_size() -> int:
    try:
        return max(1, int(os.environ.get("APPEARANCE_GRANT_BATCH", str(DEFAULT_GRANT_BATCH))))
    except ValueError:
        return DEFAULT_GRANT_BATCH

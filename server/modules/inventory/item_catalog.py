"""Hall appearance / depot prop catalog helpers."""

from __future__ import annotations

import json
import os

from core.paths import EXTRACT_DIR

_EXTRACT = os.fspath(EXTRACT_DIR)
_appearance_ids = None
_types = None


def all_appearance_ids() -> list[int]:
    global _appearance_ids
    if _appearance_ids is None:
        try:
            with open(os.path.join(_EXTRACT, "hall_props.json"), encoding="utf-8") as f:
                _appearance_ids = list(json.load(f).get("appearance_ids", []))
        except Exception as e:
            print(f"[*] hall_props.json unavailable: {e}")
            _appearance_ids = []
    return list(_appearance_ids)


def appearance_type(pid) -> str | None:
    global _types
    if _types is None:
        with open(os.path.join(_EXTRACT, "hall_props.json"), encoding="utf-8") as f:
            _types = {i: t for t, ids in json.load(f)["by_type"].items() for i in ids}
    return _types.get(int(pid))


def login_seed_cap(default: int = 128) -> int:
    """Max appearance rows put into Athlete dtsAppearancePackage at login."""
    try:
        return max(0, int(os.environ.get("APPEARANCE_LOGIN_SEED", str(default))))
    except ValueError:
        return default

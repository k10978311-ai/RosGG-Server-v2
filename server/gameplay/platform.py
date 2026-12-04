"""Operator overrides for mode, map and expansion availability.

Missing file means the defaults in the registries. A disabled Solo mode refuses
public START. An unsupported map or expansion cannot be turned on.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from gameplay.expansions import EXPANSIONS
from gameplay.maps import MAPS
from gameplay.modes import MODES
from gameplay.rulesets import advertised_hall_size


def platform_path() -> Path:
    override = os.environ.get("GAMEPLAY_PLATFORM_FILE")
    if override:
        return Path(override)
    from core.paths import DATA_DIR

    return DATA_DIR / "gameplay_platform.json"


def snapshot_path() -> Path:
    override = os.environ.get("GAMEPLAY_SNAPSHOT_FILE")
    if override:
        return Path(override)
    from core.paths import DATA_DIR

    return DATA_DIR / "gameplay_snapshot.json"


def default_document() -> dict:
    return {
        "modes": {code: {"enabled": mode.public} for code, mode in MODES.items()},
        "maps": {str(map_id): {"enabled": item.playable} for map_id, item in MAPS.items()},
        "expansions": {code: {"enabled": item.enabled} for code, item in EXPANSIONS.items()},
    }


def load(path: Path | None = None) -> dict:
    document = default_document()
    root = path or platform_path()
    if not root.is_file():
        return document
    try:
        raw = json.loads(root.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return document
    for section in ("modes", "maps", "expansions"):
        incoming = raw.get(section) or {}
        if not isinstance(incoming, dict):
            continue
        for key, value in incoming.items():
            if key in document[section] and isinstance(value, dict) and "enabled" in value:
                document[section][key]["enabled"] = bool(value["enabled"])
    return document


def save(document: dict, path: Path | None = None) -> None:
    root = path or platform_path()
    root.parent.mkdir(parents=True, exist_ok=True)
    root.write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")


def _refuse_enable(kind: str, key: str) -> str | None:
    if kind == "modes":
        if key not in MODES:
            return "unknown mode"
        return None
    if kind == "maps":
        item = MAPS.get(int(key))
        if item is None:
            return "unknown map"
        if not item.playable:
            return item.reason
        return None
    if kind == "expansions":
        item = EXPANSIONS.get(key)
        if item is None:
            return "unknown expansion"
        if item.code in ("fearless-fiord", "rostopia") or item.status == "UNVERIFIED":
            return item.reason
        return None
    return "unknown section"


def set_enabled(kind: str, key: str, enabled: bool, path: Path | None = None) -> dict:
    """Persist one availability flag. A map that is not playable, and an unverified expansion, stay off."""
    section = {"mode": "modes", "map": "maps", "expansion": "expansions"}.get(kind, kind)
    document = load(path)
    storage_key = str(int(key)) if section == "maps" else str(key)
    if section not in document or storage_key not in document[section]:
        raise KeyError(key)
    if enabled:
        reason = _refuse_enable(section, storage_key)
        if reason:
            raise ValueError(reason)
    document[section][storage_key]["enabled"] = bool(enabled)
    save(document, path)
    return document


def mode_enabled(code: str, path: Path | None = None) -> bool:
    document = load(path)
    row = document["modes"].get(code)
    return bool(row and row.get("enabled"))


def expansion_enabled(code: str, path: Path | None = None) -> bool:
    document = load(path)
    row = document["expansions"].get(code)
    return bool(row and row.get("enabled"))


def hall_team_capacity(path: Path | None = None) -> int:
    """4 unless the fireteam expansion and fireteam mode are both enabled."""
    if mode_enabled("fireteam", path) and expansion_enabled("fireteam-party", path):
        return 5
    return 4


def advertised_party_size(member_count: int, path: Path | None = None) -> int:
    return advertised_hall_size(member_count, capacity=hall_team_capacity(path))


def public_start_allowed(party_size: int, path: Path | None = None) -> bool:
    """Whether a public hall party of this size may enter matchmaking."""
    if not expansion_enabled("classic-br", path):
        return False
    size = int(party_size)
    if size <= 1:
        return mode_enabled("solo", path)
    if size == 2:
        return mode_enabled("duo", path) or mode_enabled("squad", path)
    if size <= 4:
        return mode_enabled("squad", path)
    if size == 5:
        return hall_team_capacity(path) >= 5
    return False

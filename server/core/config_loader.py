"""Optional YAML overrides for build 617289.

Reads bigworld_gateway/configs/versions/617289/*.yaml when PyYAML is installed.
Missing files yield an empty mapping. Supply prices are never filled in.
This module is not wired into the running server.
"""

from __future__ import annotations

from pathlib import Path

_VERSION_PARTS = ("versions", "617289")

# Keys accepted from version YAML. Anything else is rejected.
# Supply prices are not in this set and are never invented.
_KNOWN_KEYS = frozenset(("build", "appearance_login_seed"))


def _error_type():
    """core.exceptions.ConfigError when that class exists, otherwise ValueError."""
    module = None
    try:
        from core import exceptions as module
    except ImportError:
        try:
            from . import exceptions as module
        except ImportError:
            return ValueError
    found = getattr(module, "ConfigError", None)
    if isinstance(found, type) and issubclass(found, Exception):
        return found
    return ValueError


def load_overrides(configs_dir) -> dict:
    """Return version YAML overrides, or {} when the files or PyYAML are absent."""
    try:
        import yaml
    except ImportError:
        return {}
    if not hasattr(yaml, "safe_load"):
        return {}

    version_dir = Path(configs_dir).joinpath(*_VERSION_PARTS)
    if not version_dir.is_dir():
        return {}

    error = _error_type()
    merged = {}
    for path in sorted(version_dir.glob("*.yaml")):
        if not path.is_file():
            continue
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, UnicodeError, OSError) as exc:
            raise error(f"invalid YAML in {path.name}: {exc}") from exc
        if loaded is None:
            continue
        if not isinstance(loaded, dict):
            raise error(f"invalid YAML in {path.name}: expected a mapping")
        unknown = sorted(str(key) for key in loaded if key not in _KNOWN_KEYS)
        if unknown:
            raise error(f"unknown keys in {path.name}: {', '.join(unknown)}")
        merged.update(loaded)
    return merged

"""Re-export of ``gameplay.maps``. There is one map table."""

from gameplay.maps import MAPS, get_map, resolve_playable_map

GHILLIE_MAP_ID = 700

__all__ = ["GHILLIE_MAP_ID", "MAPS", "get_map", "resolve_playable_map"]

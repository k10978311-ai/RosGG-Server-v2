"""In-memory team survival used only when a battle registered a team key.

Solo matches do not register, so they never consult this table.
"""

from __future__ import annotations

_ALIVE: dict[str, set[int]] = {}


def reset() -> None:
    _ALIVE.clear()


def register(key: str, gids) -> None:
    _ALIVE[str(key)] = {int(gid) for gid in gids}


def note_eliminated(key, gid: int):
    """Remaining living teammates after ``gid`` is eliminated, or None if this match has no team."""
    if not key or str(key) not in _ALIVE:
        return None
    alive = _ALIVE[str(key)]
    alive.discard(int(gid))
    return len(alive)

"""Public matchmaking queue. Custom rooms never enter this list."""

from __future__ import annotations

import time

_ENTRIES: list[dict] = []


def reset() -> None:
    _ENTRIES.clear()


def note_public_start(gid: int, party_size: int, hall_mode_int) -> dict:
    row = {
        "gid": int(gid),
        "party_size": int(party_size),
        "hall_mode_int": None if hall_mode_int is None else int(hall_mode_int),
        "queued_at": time.time(),
        "queue": "public",
    }
    _ENTRIES.append(row)
    if len(_ENTRIES) > 200:
        del _ENTRIES[:-200]
    return row


def note_entered(gid: int) -> float | None:
    """Seconds this gid waited, if a public queue row exists."""
    now = time.time()
    for row in reversed(_ENTRIES):
        if row["gid"] == int(gid) and "entered_at" not in row:
            row["entered_at"] = now
            return now - row["queued_at"]
    return None


def snapshot() -> list[dict]:
    return [dict(row) for row in _ENTRIES]

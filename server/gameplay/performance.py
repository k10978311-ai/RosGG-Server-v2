"""Timings taken inside this process. Client FPS is not invented here."""

from __future__ import annotations

import json
import time
from pathlib import Path

from gameplay.maps import world_snapshot
from gameplay.rulesets import assign_team_ids


def _space_file() -> Path:
    return Path(__file__).resolve().parents[1] / "battle" / "data" / "space.json"


def measure() -> dict:
    """Time map-700 world load, queue bookkeeping, room-sized team assignment and a local tick stand-in.

    The tick loop is 2000 pure team-id assignments. It is not a substitute for the
    battle simulation tick. Client frame time is absent unless a device report is passed in later.
    """
    started = time.perf_counter()
    load_started = time.perf_counter()
    raw = json.loads(_space_file().read_text(encoding="utf-8"))
    world = world_snapshot(700)
    world_ms = (time.perf_counter() - load_started) * 1000.0

    queue_started = time.perf_counter()
    sample = []
    sample.append({"gid": 0, "party_size": 1, "hall_mode_int": 4})
    queue_ms = (time.perf_counter() - queue_started) * 1000.0

    tick_started = time.perf_counter()
    iterations = 2000
    for i in range(iterations):
        assign_team_ids(9, 1 if i % 2 == 0 else 4, fill_humans=i % 2 == 1)
    tick_ms = (time.perf_counter() - tick_started) * 1000.0

    return {
        "map_id": 700,
        "world_load_ms": round(world_ms, 3),
        "world_bytes": _space_file().stat().st_size,
        "prepare_island": world["prepare_island"],
        "space_map_id": raw.get("mapID"),
        "public_queue_ms": round(queue_ms, 3),
        "public_queue_wait_s": None,
        "assignment_loop_ms": round(tick_ms, 3),
        "assignment_iterations": iterations,
        "bot_roster_default": 9,
        "client_fps": None,
        "client_frame_ms": None,
        "total_ms": round((time.perf_counter() - started) * 1000.0, 3),
    }

"""In-process server timings. No Android device and no client FPS.

Inserts bigworld_gateway/server on sys.path, then records the appearance login
seed cap, a cold and hot supply-cache warm, and solo_engine ticks. solo_engine
is not the Android wire match. APPEARANCE_LOGIN_SEED is only read, never set.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import traceback
from pathlib import Path

GATEWAY_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = GATEWAY_ROOT / "server"
DEFAULT_OUT = GATEWAY_ROOT / "runtime" / "logs" / "perf_v4_measure.json"
_DEFAULT_CAP = 128
_SYNTHETIC_ITEMS = 5000
_HOT_CALLS = 20
_SOLO_STEPS = 40
_SOLO_DT = 1.0 / 20.0


def _install_server_path() -> None:
    server = str(SERVER_ROOT)
    if server not in sys.path:
        sys.path.insert(0, server)


def _percentile(values: list[float], pct: float) -> float:
    """Linear percentile, same rank math as tools/fps/frame_times.py."""
    ordered = sorted(values)
    count = len(ordered)
    if count == 1:
        return ordered[0]
    rank = (pct / 100.0) * (count - 1)
    low = int(rank)
    high = min(low + 1, count - 1)
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _ms(value: float) -> float:
    return round(float(value), 3)


def _appearance(login_seed_cap, login_appearance_seed) -> dict:
    import os

    env_set = "APPEARANCE_LOGIN_SEED" in os.environ
    env_value = os.environ.get("APPEARANCE_LOGIN_SEED") if env_set else None
    cap = login_seed_cap()
    items = [{"prop_id": item_id, "number": 1} for item_id in range(1, _SYNTHETIC_ITEMS + 1)]
    seeded = login_appearance_seed(items)
    length = len(seeded)
    return {
        "APPEARANCE_LOGIN_SEED": env_value,
        "login_seed_cap": cap,
        "expected_default_cap": _DEFAULT_CAP,
        "default_cap_ok": True if env_set else cap == _DEFAULT_CAP,
        "synthetic_items": _SYNTHETIC_ITEMS,
        "login_appearance_seed_length": length,
        "exceeds_cap": length > cap,
    }


def _supply() -> dict:
    import time
    import tracemalloc

    import modules.supply.cache as supply_cache

    supply_cache.invalidate()
    tracemalloc.start()
    try:
        started = time.perf_counter()
        supply_cache.warm()
        cold_ms = (time.perf_counter() - started) * 1000.0
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    blob = supply_cache.supplement_info_blob()
    hot: list[float] = []
    for _ in range(_HOT_CALLS):
        started = time.perf_counter()
        supply_cache.warm()
        hot.append((time.perf_counter() - started) * 1000.0)
    return {
        "cold_warm_ms": _ms(cold_ms),
        "blob_length": len(blob),
        "build_count": supply_cache.build_count(),
        "hot_calls": _HOT_CALLS,
        "hot_p50_ms": _ms(_percentile(hot, 50)),
        "hot_p95_ms": _ms(_percentile(hot, 95)),
        "tracemalloc_peak_bytes": int(peak),
    }


def _solo_run(bot_count: int) -> dict:
    import time

    from solo_engine.config import SoloMatchConfig
    from solo_engine.engine import SoloEngine

    engine = SoloEngine()
    match = engine.create_match(
        [("perf-human", "Perf")],
        SoloMatchConfig(bot_count=bot_count, seed=1),
    )
    engine.mark_loaded("perf-human")
    samples: list[float] = []
    for _ in range(_SOLO_STEPS):
        started = time.perf_counter()
        engine.step(_SOLO_DT)
        samples.append((time.perf_counter() - started) * 1000.0)
    return {
        "bot_count": bot_count,
        "humans": 1,
        "seed": 1,
        "steps": _SOLO_STEPS,
        "dt_s": round(_SOLO_DT, 6),
        "phase": match.phase.name,
        "p50_ms": _ms(_percentile(samples, 50)),
        "p95_ms": _ms(_percentile(samples, 95)),
        "max_ms": _ms(max(samples)),
    }


def _collect() -> dict:
    from modules.inventory.depot_service import login_appearance_seed
    from modules.inventory.item_catalog import login_seed_cap

    appearance = _appearance(login_seed_cap, login_appearance_seed)
    supply = _supply()
    solo = {
        "note": "This simulator is not the Android wire match.",
        "dt_s": round(_SOLO_DT, 6),
        "steps": _SOLO_STEPS,
        "runs": [_solo_run(9), _solo_run(40)],
    }
    return {
        "kind": "server_runtime",
        "device_measured": False,
        "client_fps": None,
        "appearance_seed": appearance,
        "supply_cache": supply,
        "solo_engine": solo,
    }


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Measure in-process gateway runtime costs.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="JSON path to write")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    _install_server_path()
    captured = io.StringIO()
    try:
        with contextlib.redirect_stdout(captured):
            payload = _collect()
    except Exception as exc:
        traceback.print_exc()
        sys.stdout.write(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}) + "\n")
        return 1
    notice = captured.getvalue().strip()
    if notice:
        payload["captured_stdout"] = notice
    text = json.dumps(payload, indent=2) + "\n"
    out = Path(args.out)
    if not out.is_absolute():
        out = Path.cwd() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    seed = payload["appearance_seed"]
    if seed["exceeds_cap"] or not seed["default_cap_ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

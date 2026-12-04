"""Parse Android `dumpsys gfxinfo <package> framestats` text.

Frame time is the increase in the PROFILEDATA FrameCompleted column, in
nanoseconds, divided by 1e6. Rows that do not move that timestamp forward are
ignored. Summary percentile lines are used only when PROFILEDATA yields no
deltas. This module does not contact a device unless the CLI is given --adb.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys

_JANK_MS = 16.67
_PERCENTILE = re.compile(
    r"(?i)(?<!\d)(50|95|99)\s*(?:st|nd|rd|th)\s+percentile\s*:\s*"
    r"([0-9]+(?:\.[0-9]+)?)\s*ms\b"
)
_PACKAGE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
_TIMING_KEYS = ("fps", "avg_ms", "p50_ms", "p95_ms", "p99_ms", "max_ms")


def _round(value: float | None, places: int) -> float | None:
    if value is None:
        return None
    return round(float(value), places)


def _percentile(values: list[float], pct: float) -> float | None:
    """Linear percentile. `pct` is 50, 95, or 99."""
    if not values:
        return None
    ordered = sorted(values)
    count = len(ordered)
    if count == 1:
        return ordered[0]
    rank = (pct / 100.0) * (count - 1)
    low = int(rank)
    high = min(low + 1, count - 1)
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _result(
    *,
    frames: int,
    fps: float | None,
    avg_ms: float | None,
    p50_ms: float | None,
    p95_ms: float | None,
    p99_ms: float | None,
    max_ms: float | None,
    jank_over_16ms: int | None,
    source: str,
) -> dict:
    return {
        "frames": frames,
        "fps": fps,
        "avg_ms": avg_ms,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "p99_ms": p99_ms,
        "max_ms": max_ms,
        "jank_over_16ms": jank_over_16ms,
        "source": source,
    }


def _empty() -> dict:
    return _result(
        frames=0,
        fps=None,
        avg_ms=None,
        p50_ms=None,
        p95_ms=None,
        p99_ms=None,
        max_ms=None,
        jank_over_16ms=None,
        source="empty",
    )


def _frame_completed_index(line: str) -> int | None:
    if "FrameCompleted" not in line or "," not in line:
        return None
    for index, cell in enumerate(line.split(",")):
        if cell.strip() == "FrameCompleted":
            return index
    return None


def _parse_timestamp(token: str) -> int | None:
    """FrameCompleted is a decimal timestamp. Flags elsewhere may be hex."""
    token = token.strip()
    if not token:
        return None
    try:
        if token.lower().startswith("0x"):
            return int(token, 16)
        return int(token, 10)
    except ValueError:
        return None


def _profile_deltas(text: str) -> list[float]:
    """Milliseconds between consecutive increasing FrameCompleted samples."""
    lines = text.splitlines()
    deltas: list[float] = []
    index = 0
    count = len(lines)
    while index < count:
        column = _frame_completed_index(lines[index])
        if column is None:
            index += 1
            continue
        index += 1
        previous: int | None = None
        while index < count:
            if _frame_completed_index(lines[index]) is not None:
                break
            raw = lines[index].strip()
            index += 1
            if not raw or "," not in raw:
                break
            parts = raw.split(",")
            if column >= len(parts):
                continue
            timestamp = _parse_timestamp(parts[column])
            if timestamp is None or timestamp <= 0:
                continue
            if previous is None:
                previous = timestamp
                continue
            if timestamp <= previous:
                continue
            deltas.append((timestamp - previous) / 1e6)
            previous = timestamp
    return deltas


def _read_percentiles(text: str) -> dict[int, float]:
    found: dict[int, float] = {}
    for match in _PERCENTILE.finditer(text):
        key = int(match.group(1))
        if key not in found:
            found[key] = float(match.group(2))
    return found


def _from_deltas(deltas: list[float]) -> dict:
    total = sum(deltas)
    fps = (len(deltas) / (total / 1000.0)) if total > 0 else None
    return _result(
        frames=len(deltas),
        fps=_round(fps, 3),
        avg_ms=_round(total / len(deltas), 6) if deltas else None,
        p50_ms=_round(_percentile(deltas, 50), 6),
        p95_ms=_round(_percentile(deltas, 95), 6),
        p99_ms=_round(_percentile(deltas, 99), 6),
        max_ms=_round(max(deltas), 6) if deltas else None,
        jank_over_16ms=sum(1 for sample in deltas if sample > _JANK_MS),
        source="profiledata",
    )


def parse_gfxinfo(text: str) -> dict:
    """Return frame stats. Never synthesizes frames that are not in `text`."""
    if not isinstance(text, str):
        raise TypeError("parse_gfxinfo expects str")
    if text.startswith("\ufeff"):
        text = text[1:]
    deltas = _profile_deltas(text)
    if deltas:
        return _from_deltas(deltas)
    percentiles = _read_percentiles(text)
    if percentiles:
        return _result(
            frames=0,
            fps=None,
            avg_ms=None,
            p50_ms=_round(percentiles.get(50), 6),
            p95_ms=_round(percentiles.get(95), 6),
            p99_ms=_round(percentiles.get(99), 6),
            max_ms=None,
            jank_over_16ms=None,
            source="percentiles",
        )
    return _empty()


def _write_json(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, indent=2) + "\n")


def _fail(message: str, code: int = 2) -> int:
    text = (message or "failed").strip()
    if len(text) > 500:
        text = text[:500]
    _write_json({"ok": False, "error": text})
    return code


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _from_adb(package: str) -> int:
    if not _PACKAGE.fullmatch(package):
        return _fail(f"invalid package name: {package}")
    adb = shutil.which("adb")
    if not adb:
        return _fail("adb is not on PATH")
    command = [adb, "shell", "dumpsys", "gfxinfo", package, "framestats"]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _fail("adb timed out; device may be missing")
    except OSError as exc:
        return _fail(f"adb failed to start: {exc}")
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    err_l = stderr.lower()
    out_l = stdout.lower()
    if (
        completed.returncode != 0
        or "no devices" in err_l
        or "no devices" in out_l
        or "device offline" in err_l
        or "unauthorized" in err_l
    ):
        return _fail(stderr.strip() or stdout.strip() or f"adb exited {completed.returncode}")
    if not stdout.strip():
        return _fail(stderr.strip() or "adb returned no framestats output")
    if (
        "no process found" in out_l
        or "can't find service" in out_l
        or stdout.strip().lower().startswith("error")
    ):
        return _fail(stdout.strip())
    _write_json(parse_gfxinfo(stdout))
    return 0


def _csv_block(timestamps: list[int]) -> str:
    header = [
        "Flags",
        "IntendedVsync",
        "Vsync",
        "OldestInputEvent",
        "NewestInputEvent",
        "HandleInputStart",
        "AnimationStart",
        "PerformTraversalsStart",
        "DrawStart",
        "SyncQueued",
        "SyncStart",
        "IssueDrawCommandsStart",
        "SwapBuffers",
        "FrameCompleted",
        "DequeueBufferDuration",
        "QueueBufferDuration",
        "GpuCompleted",
    ]
    column = header.index("FrameCompleted")
    lines = ["---PROFILEDATA---", ",".join(header)]
    for row_index, timestamp in enumerate(timestamps):
        row = ["0"] * len(header)
        row[0] = "0x1" if row_index % 2 else "0"
        row[column] = str(timestamp)
        lines.append(",".join(row))
    lines.append("---PROFILEDATA---")
    return "\n".join(lines)


def _self_check() -> int:
    """Parser fixture only. The numbers are not from a device."""
    base = 1_000_000_000
    step = 16_600_000
    stamps = [base + i * step for i in range(5)]
    text = (
        _csv_block(stamps)
        + "\n50th percentile: 8ms\n95th percentile: 40ms\n99th percentile: 50ms\n"
    )
    got = parse_gfxinfo(text)
    errors: list[str] = []

    def need(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    need(got["source"] == "profiledata", f"source {got['source']}")
    need(got["frames"] == 4, f"frames {got['frames']}")
    need(got["fps"] is not None and 59.0 <= got["fps"] <= 61.5, f"fps {got['fps']}")
    need(got["jank_over_16ms"] == 0, f"jank {got['jank_over_16ms']}")
    need(got["p50_ms"] is not None and abs(got["p50_ms"] - 16.6) < 0.05, f"p50 {got['p50_ms']}")
    need(got["avg_ms"] is not None and abs(got["avg_ms"] - 16.6) < 0.05, f"avg {got['avg_ms']}")
    need(got["p50_ms"] != 8, "percentile line replaced PROFILEDATA")

    empty = parse_gfxinfo("")
    need(empty["frames"] == 0 and empty["source"] == "empty", "empty source")
    need(all(empty[key] is None for key in _TIMING_KEYS), "empty timings")
    blank = parse_gfxinfo("   \n\n")
    need(blank["frames"] == 0 and blank["source"] == "empty", "blank source")
    summary = parse_gfxinfo("Total frames rendered: 500\nJanky frames: 10 (2.00%)\n")
    need(summary["frames"] == 0 and summary["fps"] is None, "summary invented frames")

    percentiles = parse_gfxinfo("50th percentile: 8ms\n95th percentile: 12ms\n99th percentile: 21ms\n")
    need(percentiles["source"] == "percentiles" and percentiles["frames"] == 0, "percentile source")
    need(percentiles["p50_ms"] == 8 and percentiles["p95_ms"] == 12 and percentiles["p99_ms"] == 21, "percentile values")
    need(percentiles["fps"] is None and percentiles["max_ms"] is None, "percentile invented timings")

    backwards = parse_gfxinfo(_csv_block([1_000_000, 3_000_000, 2_000_000, 5_000_000]))
    need(backwards["frames"] == 2, f"non-increasing frames {backwards['frames']}")
    need(
        backwards["max_ms"] is not None and abs(backwards["max_ms"] - 2.0) < 0.001,
        f"non-increasing max {backwards['max_ms']}",
    )
    skipped = parse_gfxinfo(_csv_block([1_000_000, 0, 5_000_000]))
    need(
        skipped["frames"] == 1 and skipped["avg_ms"] is not None and abs(skipped["avg_ms"] - 4.0) < 0.001,
        f"zero row {skipped}",
    )
    jank = parse_gfxinfo(_csv_block([1_000_000_000, 1_000_000_000 + 20_000_000]))
    need(jank["frames"] == 1 and jank["jank_over_16ms"] == 1, f"jank count {jank['jank_over_16ms']}")

    if errors:
        return _fail("self-check failed: " + "; ".join(errors), code=1)
    _write_json(got)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Parse dumpsys gfxinfo framestats text.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="Path to a saved gfxinfo framestats dump")
    group.add_argument("--adb", metavar="PACKAGE", help="Run adb shell dumpsys gfxinfo PACKAGE framestats")
    group.add_argument("--self-check", action="store_true", help="Check the parser against a built-in fixture")
    args = parser.parse_args(argv)
    if args.self_check:
        return _self_check()
    if args.text:
        try:
            payload = parse_gfxinfo(_read_text(args.text))
        except OSError as exc:
            return _fail(f"cannot read {args.text}: {exc.strerror or exc}")
        _write_json(payload)
        return 0
    return _from_adb(args.adb)


if __name__ == "__main__":
    sys.exit(main())

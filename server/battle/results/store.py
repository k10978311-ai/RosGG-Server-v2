"""Match results kept by the gateway (checklist 19.11 survival time, 19.16 save match result).

Match.finish() calls save() once per match. Each result is one JSON line in
server/match_results.jsonl (MATCH_RESULTS_FILE overrides the path). save() and history()
read match_results.PATH at call time. That binding lives on the root shim, whose __file__
is server/match_results.py, so the JSONL stays next to the shim. Nothing reads it back yet:
the profile record screens (lane 1, profile_screens.py) and rewards (19.12-19.17) can build on it.
"""
import json
import os
import time


from core.paths import MATCH_RESULTS_FILE, as_str

PATH = os.environ.get("MATCH_RESULTS_FILE") or as_str(MATCH_RESULTS_FILE)


def _results_path():
    """MATCH_RESULTS_FILE env, else PATH. Tests patch PATH or set the env."""
    return os.environ.get("MATCH_RESULTS_FILE") or PATH


def survival_seconds(match, now=None):
    """Seconds from the match start (avatar entered the battle) to now."""
    t0 = getattr(match, "t_start", None)
    return int((now or time.time()) - t0) if t0 else 0


def save(match, gid, nickname, rank, total, won, log=print):
    rec = {"time": int(time.time()), "gid": gid, "nickname": nickname, "map": getattr(match, "map_id", 0),
           "rank": rank, "total": total, "won": bool(won), "survival_s": survival_seconds(match),
           "kills": getattr(match, "kills", 0), "collected": getattr(match, "collected", 0),
           "cause": "win" if won else getattr(match, "death_cause", "zone")}
    path = _results_path()
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        log("      [BATTLE] result saved: %s" % json.dumps(rec))
    except OSError as e:
        log("      [BATTLE] result save failed: %r" % e)
    return rec


def history(gid=None):
    """Saved results, oldest first (optionally for one gid)."""
    path = _results_path()
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if gid is None or rec.get("gid") == gid:
                out.append(rec)
    return out

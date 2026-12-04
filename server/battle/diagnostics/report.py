"""Text form of a match snapshot. Read-only."""

from __future__ import annotations


def format_report(diag) -> str:
    snap = diag.snapshot()
    lines = [
        "stage=%s ready=%s closed=%s slots=%s" % (
            snap["stage"], snap["client_ready"], snap["closed"], snap["slots"]),
        "out=%s bytes=%s in=%s errors=%s" % (
            snap["out_count"], snap["out_bytes"], snap["in_count"], len(snap["errors"])),
    ]
    for person in snap["combatants"]:
        lines.append(
            "%s %s life=%s hp=%.0f alive=%s" % (
                "bot" if person["bot"] else "human",
                person["id"], person["life"], person["hp"], person["alive"])
        )
    for kind, detail in snap["errors"]:
        lines.append("ERR %s %s" % (kind, detail))
    prof = diag.profiler.summary()
    lines.append("profile n=%s mean_ms=%s" % (prof.get("n"), prof.get("mean_ms")))
    return "\n".join(lines)


def debug_pulse(session) -> None:
    """One line of match state. Safe to call from a timer; never raises."""
    try:
        flow = getattr(session, "flow", None)
        player = getattr(session, "player", None)
        pos = getattr(player, "position", None) if player is not None else None
        now = session._now() if hasattr(session, "_now") else None
        seen = getattr(session, "_debug_pos_at", None)
        age = (now - seen) if now is not None and seen is not None else None
        plane = getattr(session, "plane_module", None)
        plane_y = None
        if plane is not None and hasattr(plane, "position_at") and now is not None:
            plane_y = plane.position_at(now)[0][1]
        space = getattr(session, "space_module", None)
        defaults = getattr(space, "defaults", {}) or {}
        jump = getattr(session, "jump_module", None)
        pos_txt = "none" if not pos else "(%.0f, %.0f, %.0f)" % pos
        session._log(
            "      [DEBUG] stage=%s pos=%s src=%s age=%s plane_y=%s status=%s alive=%s "
            "boards=%s aboard=%s off_plane=%s life=%s hp=%s downed=%s kills=%s"
            % (
                getattr(flow, "stage", None),
                pos_txt,
                getattr(session, "_debug_pos_src", None),
                "none" if age is None else "%.1fs" % age,
                "none" if plane_y is None else "%.0f" % plane_y,
                defaults.get("gameStatus"),
                defaults.get("aliveNum"),
                getattr(plane, "board_sends", None),
                getattr(plane, "human_aboard", None),
                getattr(jump, "off_plane", None),
                getattr(player, "lifecycle", None),
                "none" if player is None else "%.0f" % float(player.health),
                getattr(player, "downed", None),
                getattr(flow, "kills", None),
            )
        )
    except Exception as exc:
        log = getattr(session, "_log", None)
        if callable(log):
            log("      [DEBUG] pulse failed: %r" % (exc,))


def start_debug_pulse(session, every=5.0) -> None:
    """Log match state immediately and every ``every`` seconds until the session closes."""
    if getattr(session, "_debug_pulse", False) or getattr(session, "closed", False):
        return
    session._debug_pulse = True

    def tick():
        if getattr(session, "closed", False):
            return
        debug_pulse(session)
        schedule = getattr(session, "schedule", None)
        if callable(schedule):
            schedule(every, tick)

    tick()

"""Read-only snapshot of the match and each combatant. Match stage and player life are separate."""

from __future__ import annotations


def inspect_match(session, diag):
    flow = getattr(session, "flow", None)
    people = []
    for person in (getattr(session, "combatants", None) or {}).values():
        pos = getattr(person, "position", None)
        people.append({
            "id": getattr(person, "player_id", None),
            "bot": bool(getattr(person, "is_bot", False)),
            "life": getattr(person, "lifecycle", None),
            "alive": bool(getattr(person, "alive", False)),
            "hp": float(getattr(person, "health", 0.0) or 0.0),
            "pos": tuple(pos) if pos else None,
        })
    return {
        "stage": getattr(flow, "stage", None),
        "client_ready": bool(getattr(session, "client_ready", False)),
        "closed": bool(getattr(session, "closed", False)),
        "slots": int(getattr(flow, "slots", 0) or 0) if flow is not None else 0,
        "combatants": people,
        "transitions": list(diag.transitions.rows),
        "errors": list(diag.errors.rows),
        "out_count": diag.packets.out_count,
        "out_bytes": diag.packets.out_bytes,
        "in_count": diag.packets.in_count,
    }

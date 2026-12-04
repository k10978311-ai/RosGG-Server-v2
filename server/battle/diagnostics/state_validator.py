"""Match stage versus each combatant's own lifecycle.

The aircraft can still be in flight while one participant is already in freefall.
This check records that. It does not pull anyone back to an earlier stage.
"""

from __future__ import annotations

# Wider than a single global pose: bots keep their own life while the human moves on.
_OK = {
    "waiting": {"MATCH_LOADING", "PREPARATION", "AIRCRAFT"},
    "aircraft": {"MATCH_LOADING", "PREPARATION", "AIRCRAFT", "PARACHUTE"},
    "parachute": {"AIRCRAFT", "PARACHUTE", "GROUND"},
    "ground": {"PARACHUTE", "GROUND", "VEHICLE", "ELIMINATED"},
    "results": {"GROUND", "VEHICLE", "ELIMINATED", "RESULTS", "SPECTATOR"},
    "lobby": {"ELIMINATED", "RESULTS", "SPECTATOR", "GROUND"},
}


class StateValidator:
    def check(self, session):
        flow = getattr(session, "flow", None)
        stage = getattr(flow, "stage", None)
        allowed = _OK.get(stage)
        if not allowed:
            return []
        issues = []
        for person in (getattr(session, "combatants", None) or {}).values():
            life = str(getattr(person, "lifecycle", "") or "")
            if life in allowed:
                continue
            who = "bot" if getattr(person, "is_bot", False) else "human"
            issues.append("%s life %s is outside match stage %s" % (who, life, stage))
        return issues

"""Landing and altitude checks. A mismatch is logged. The player is not moved."""

from __future__ import annotations


class PhysicsValidator:
    def check(self, session):
        issues = []
        flow = getattr(session, "flow", None)
        stage = getattr(flow, "stage", None)
        player = getattr(session, "player", None)
        pos = getattr(player, "position", None) if player is not None else None
        if stage == "ground" and pos and len(pos) >= 3 and float(pos[1]) > 8000.0:
            issues.append("ground stage while the human is still above y 8000 (%.0f)" % float(pos[1]))
        if stage == "parachute" and pos and len(pos) >= 3 and float(pos[1]) < -2000.0:
            issues.append("parachute stage below y -2000 (%.0f)" % float(pos[1]))
        jump = getattr(session, "jump_module", None)
        if jump is not None and getattr(jump, "landed", False) and stage not in ("ground", "results", "lobby", None):
            issues.append("jump module landed while the match stage is %s" % stage)
        return issues

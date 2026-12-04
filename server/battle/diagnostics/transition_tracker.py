"""Every forward match-stage change, in order. Does not enter stages itself."""

from __future__ import annotations


class TransitionTracker:
    def __init__(self):
        self.rows = []

    def record(self, stage, reason, at):
        self.rows.append((str(stage), str(reason)[:120], float(at)))

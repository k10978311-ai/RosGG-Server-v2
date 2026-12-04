"""Reject coordinates that cannot be a map position. Does not move the player."""

from __future__ import annotations

import math

MAP_LIMIT = 1.0e6


def check_xyz(x, y, z, *, client_ready=False):
    issues = []
    vals = (float(x), float(y), float(z))
    if any(not math.isfinite(v) for v in vals):
        issues.append("non-finite position %s" % (vals,))
        return issues
    if any(abs(v) > MAP_LIMIT for v in vals):
        issues.append("position outside map limits %s" % (vals,))
    if client_ready and vals == (0.0, 0.0, 0.0):
        issues.append("origin position after the match started")
    return issues


class PositionValidator:
    def check(self, x, y, z, *, client_ready=False):
        return check_xyz(x, y, z, client_ready=client_ready)

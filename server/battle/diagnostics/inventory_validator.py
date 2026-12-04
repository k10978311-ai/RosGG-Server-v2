"""Bag and gun-slot checks. Nothing is granted or removed."""

from __future__ import annotations


class InventoryValidator:
    def check(self, session):
        issues = []
        mags = getattr(session, "weapon_mags", None)
        if isinstance(mags, list):
            for i, n in enumerate(mags):
                if int(n or 0) < 0:
                    issues.append("negative magazine at slot %s" % i)
        package = getattr(session, "match_package", None)
        folded = getattr(package, "folded", None) if package is not None else None
        if isinstance(folded, dict):
            for pid, n in folded.items():
                if int(n or 0) < 0:
                    issues.append("negative stack prop %s" % pid)
        return issues

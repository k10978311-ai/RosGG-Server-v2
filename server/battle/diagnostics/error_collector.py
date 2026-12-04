"""Structured gameplay errors. Recording an error does not change the match."""

from __future__ import annotations


class ErrorCollector:
    def __init__(self):
        self.rows = []

    def add(self, kind: str, detail: str) -> bool:
        text = str(detail)[:300]
        row = (str(kind)[:32], text)
        if row in self.rows[-8:]:
            return False
        self.rows.append(row)
        if len(self.rows) > 200:
            del self.rows[:100]
        return True

    def by_kind(self, kind: str):
        return [detail for name, detail in self.rows if name == kind]

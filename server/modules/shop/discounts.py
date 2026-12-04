"""Mall discount helpers (v1: catalog prices are authoritative)."""

from __future__ import annotations


def apply_discount(price: int, _goods_id=None) -> int:
    return int(price or 0)

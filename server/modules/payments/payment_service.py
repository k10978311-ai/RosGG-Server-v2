"""Resolve diamond grant amounts for Top-up goods ids."""

from __future__ import annotations

from . import payment_repository, sandbox_provider


def diamonds_for_goods(goods_id: str) -> tuple[int, int]:
    """(ingot, bonus) from PayGoods table, else bid heuristic."""
    return payment_repository.grant(goods_id) or sandbox_provider.diamonds_for_bid(goods_id)


def total_diamonds(goods_id: str) -> int:
    ingot, bonus = diamonds_for_goods(goods_id)
    return int(ingot) + int(bonus)

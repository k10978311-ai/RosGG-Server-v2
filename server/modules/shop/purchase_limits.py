"""Purchase limit stubs (private server: unlimited unless linked API refuses)."""

from __future__ import annotations

import os

MALL_MAX_NUM = int(os.environ.get("MALL_MAX_NUM", "99") or 99)


def within_limit(_goods_id, num: int = 1) -> bool:
    return 1 <= int(num) <= MALL_MAX_NUM

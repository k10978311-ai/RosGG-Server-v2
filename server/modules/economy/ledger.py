"""Ledger reason helpers for RoS_Server gateway purchase/topup paths."""

from __future__ import annotations

import re


def sanitize_reason(reason: str) -> str:
    """RoS_Server only accepts ^[a-z0-9_.:-]+$ (max 64)."""
    import infrastructure.api.account_link as account_link
    return account_link.ledger_reason(reason)

def local_reason(reason: str) -> str:
    text = re.sub(r"[^a-z0-9_.:-]+", ".", str(reason).lower()).strip(".")[:64]
    return text or "gateway"

"""Per-session free-draw state + idempotent paid-draw ledger.

Odds remain development defaults (uniform). Ledger prevents duplicate charge/grant when the
same ``request_id`` is settled twice (linked RoS purchase replay or gateway retry).
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any

from modules.catalog.supply import SupplyState

_LOCK = threading.Lock()
# request_id -> {sid, currency, multi, price, prizes, ts}
_LEDGER: dict[str, dict[str, Any]] = {}
_MAX_LEDGER = 512


def new_request_id() -> str:
    return uuid.uuid4().hex


def lookup(request_id: str) -> dict[str, Any] | None:
    with _LOCK:
        row = _LEDGER.get(str(request_id))
        return dict(row) if row else None


def remember(request_id: str, *, sid: int, currency: int, multi: bool, price: int, prizes: list[int]) -> None:
    with _LOCK:
        if len(_LEDGER) >= _MAX_LEDGER:
            oldest = sorted(_LEDGER.items(), key=lambda kv: kv[1].get("ts", 0))[:64]
            for key, _ in oldest:
                _LEDGER.pop(key, None)
        _LEDGER[str(request_id)] = {
            "sid": int(sid),
            "currency": int(currency),
            "multi": bool(multi),
            "price": int(price),
            "prizes": [int(p) for p in prizes],
            "ts": time.time(),
        }


def append_account_history(load_accounts, save_account, key: str, entry: dict) -> None:
    """Persist a short draw history list under saved_accounts[key] (best-effort, unlinked)."""
    try:
        blob = load_accounts().get(key) or {}
        rows = list(blob.get("draws") or [])
        rows.append(entry)
        blob["draws"] = rows[-100:]
        save_account(key, blob)
    except Exception:
        pass

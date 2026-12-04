"""Record one event. Never raises. Does not touch the disk."""

import time

from analytics.buffer import EventBuffer
from analytics.schemas import clean

_BUFFER = EventBuffer()


def collect(name: str, **fields) -> bool:
    try:
        _BUFFER.append({
            "name": str(name)[:64],
            "at": time.monotonic(),
            "fields": clean(fields),
        })
        return True
    except Exception:
        return False


def snapshot() -> list:
    return _BUFFER.items()


def dropped() -> int:
    return _BUFFER.dropped


def reset() -> None:
    _BUFFER.clear()

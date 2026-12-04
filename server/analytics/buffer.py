"""Bounded in-process queue. Full buffer drops the oldest event."""

from collections import deque


class EventBuffer:
    def __init__(self, maxlen: int = 2048) -> None:
        self._rows = deque(maxlen=max(1, int(maxlen)))
        self.dropped = 0

    def append(self, row: dict) -> None:
        if len(self._rows) == self._rows.maxlen:
            self.dropped += 1
        self._rows.append(row)

    def items(self) -> list:
        return list(self._rows)

    def clear(self) -> None:
        self._rows.clear()
        self.dropped = 0

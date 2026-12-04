"""One TCP+UDP bind shared by the TCP and UDP services.

``start_tcp_gate`` listens on 20001 and 25000 for both protocols. A second
service must not call it again.
"""

from __future__ import annotations

import asyncio


class SharedListeners:
    def __init__(self, start_gates) -> None:
        self._start_gates = start_gates
        self.task = None

    async def start(self) -> None:
        if self.task is not None:
            return
        self.task = asyncio.create_task(self._start_gates(), name="tcp-udp")
        await asyncio.sleep(0)
        if self.task.done():
            self.task.result()

    async def stop(self) -> None:
        task = self.task
        self.task = None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

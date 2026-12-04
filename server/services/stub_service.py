"""UniSDK stub on port 8080. ``STUB_8080=off`` is honored inside ``start_stub_8080``."""

import threading

from .base import BaseService


class StubService(BaseService):
    name = "stub-8080"

    def __init__(self, gateway) -> None:
        self._start_stub = gateway.start_stub_8080
        self._thread = None

    async def start(self) -> None:
        self._thread = threading.Thread(target=self._start_stub, name=self.name, daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._thread = None

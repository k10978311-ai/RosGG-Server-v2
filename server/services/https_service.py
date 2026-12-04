"""HTTPS on port 443. The listener is the existing ``start_https_server`` thread."""

import threading

from .base import BaseService


class HTTPSService(BaseService):
    name = "https"

    def __init__(self, gateway) -> None:
        self._start_https = gateway.start_https_server
        self._thread = None

    async def start(self) -> None:
        self._thread = threading.Thread(target=self._start_https, name=self.name, daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._thread = None

"""HTTP on port 80. The listener is the existing ``start_http_server`` thread."""

import threading

from .base import BaseService


class HTTPService(BaseService):
    name = "http"

    def __init__(self, gateway) -> None:
        self._start_http = gateway.start_http_server
        self._thread = None

    async def start(self) -> None:
        self._thread = threading.Thread(target=self._start_http, name=self.name, daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._thread = None

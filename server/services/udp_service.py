"""UDP gate. Binds only through the shared TCP/UDP listener task."""

from .base import BaseService


class UDPService(BaseService):
    name = "udp"

    def __init__(self, listeners) -> None:
        self.listeners = listeners

    async def start(self) -> None:
        await self.listeners.start()

    async def stop(self) -> None:
        # TCPService.stop cancels the shared task. A second cancel is a no-op.
        await self.listeners.stop()

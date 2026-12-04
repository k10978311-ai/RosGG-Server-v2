"""TCP gate. The datagram endpoints are the same ``SharedListeners`` task."""

from .base import BaseService


class TCPService(BaseService):
    name = "tcp"

    def __init__(self, listeners) -> None:
        self.listeners = listeners

    @property
    def task(self):
        return self.listeners.task

    async def start(self) -> None:
        await self.listeners.start()

    async def stop(self) -> None:
        await self.listeners.stop()

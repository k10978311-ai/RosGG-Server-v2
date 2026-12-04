"""Server-list heartbeat. Started only when the API link is on, as ``ros_server`` did."""

import os

from .base import BaseService


class RegistryService(BaseService):
    name = "registry"

    def __init__(self, gateway) -> None:
        self._gateway = gateway
        self._started = False

    async def start(self) -> None:
        if not self._gateway.account_link.enabled():
            return
        if os.environ.get("SERVER_HEARTBEAT", "on") == "off":
            return
        self._gateway.server_registry.start()
        self._started = True

    async def stop(self) -> None:
        self._started = False

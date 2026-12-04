"""Assemble the gateway process.

``build_container`` records settings. ``create_application`` registers the
listeners. Nothing here binds a socket at import time.
"""

import os

from core.config import (
    api_linked,
    appearance_login_seed,
    ros_pc_ip,
    solo_bot_count,
    unlock_all,
    validate_settings,
)
from core.container import ServiceContainer
from core.paths import SERVER_ROOT


def create_application(gateway):
    """HTTP, HTTPS, the 8080 stub, the heartbeat, then one TCP+UDP listener task."""
    from core.application import GatewayApplication
    from services.gate_listeners import SharedListeners
    from services.http_service import HTTPService
    from services.https_service import HTTPSService
    from services.manager import ServiceManager
    from services.registry_service import RegistryService
    from services.stub_service import StubService
    from services.tcp_service import TCPService
    from services.udp_service import UDPService

    listeners = SharedListeners(gateway.start_tcp_gate)
    manager = ServiceManager()
    manager.register(HTTPService(gateway))
    manager.register(HTTPSService(gateway))
    manager.register(StubService(gateway))
    manager.register(RegistryService(gateway))
    manager.register(TCPService(listeners))
    manager.register(UDPService(listeners))
    return GatewayApplication(manager)


def build_container() -> ServiceContainer:
    validate_settings()
    container = ServiceContainer()
    container.register("ros_pc_ip", ros_pc_ip())
    container.register("api_linked", api_linked())
    container.register("unlock_all", unlock_all())
    container.register("appearance_login_seed", appearance_login_seed())
    container.register("solo_bot_count", solo_bot_count())
    return container


def main() -> None:
    """Start the gateway. Working directory matches the historical ``server/`` launch."""
    os.chdir(SERVER_ROOT)
    validate_settings()
    from services.launcher import launch

    launch()

"""Start the gateway after settings have been checked."""


def launch() -> None:
    import network.udp.gateway as gateway
    from core.bootstrap import create_application

    create_application(gateway).run()

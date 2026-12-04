"""Test-only stitch for fixtures that drop modules from sys.modules.

``start.cmd`` does not import this. A compatibility test calls ``bind_for_tests``
after ``import ros_server`` so the already-loaded Athlete handlers see the same
``account_link``, mailbox, and shop objects the test patches. It assigns those
names on ``lobby.runtime``, ``network.udp.gateway``, ``sessions.state``, and
``protocol.athlete.handlers.requests``. It does not scan ``sys.modules``.
"""

from __future__ import annotations

import sys


def bind_for_tests() -> None:
    import infrastructure.api.account_link as account_link
    import infrastructure.monitoring.perf_monitor as perf_monitor
    import lobby.runtime as runtime
    import modules.mail.mailbox as lobby_mail
    import modules.supply.cache as supply_cache
    import modules.supply.supply_catalog as supply_catalog
    import modules.supply.supply_service as supply_service
    import network.udp.gateway as udp
    import protocol.athlete.handlers.requests as handlers
    import protocol.athlete.requests as athlete_requests
    import protocol.codecs.bwdefs as bwdefs
    import sessions.state as state
    from modules.shop import purchase_service as shop_purchase

    aligned = {
        "account_link": account_link,
        "athlete_requests": athlete_requests,
        "bwdefs": bwdefs,
        "perf_monitor": perf_monitor,
        "supply_cache": supply_cache,
    }
    for owner in (runtime, handlers, udp, state):
        for name, value in aligned.items():
            if hasattr(owner, name):
                setattr(owner, name, value)
    athlete_requests.set_listing_source(account_link.store_listings)
    shop_purchase.shop_catalog.set_listing_source(account_link.store_listings)   # may be another reload
    supply_catalog.supply_cache = supply_cache
    handlers.supply_service = supply_service
    handlers.shop_purchase = shop_purchase
    handlers.lobby_mail = lobby_mail
    runtime.lobby_mail = lobby_mail
    facade = sys.modules.get("ros_server")
    if facade is not None:
        for name, value in aligned.items():
            setattr(facade, name, value)
        facade.lobby_mail = lobby_mail

# Module dependencies

Imports are rooted at `server/`. Packages must not import each other in a cycle at import time.

## Start

```
main.py or server/__main__.py
  -> core.bootstrap.main
    -> core.config.validate_settings
    -> services.launcher.launch
      -> network.udp.gateway
      -> core.bootstrap.create_application
        -> services (http, https, stub, registry, tcp, udp)
```

`network.udp.gateway` imports `lobby.runtime`, `network.tcp.gate`, `sessions.state`, and `protocol.athlete.handlers.requests`.

`lobby.runtime` imports the domain packages (`modules.economy`, `modules.supply`, `modules.shop`, `modules.payments`, `modules.mail`, `modules.social`, `modules.teams`, `modules.season`, `lobby.*`, `infrastructure.*`) and `sessions.state`. It does not import `network.udp.gateway`.

`AthleteHandlers` imports `lobby.runtime` and `sessions.state`. It does not import the UDP module. Attribute access that is not a handler method falls through to the `GateUDP` instance.

`network.http.server` imports `lobby.runtime` only when a request or `start_http_server` runs.

## Battle

```
network.udp.gateway.datagram_received
  -> battle.wire (package)
      -> battle.wire.codec
      -> battle.wire.match
  -> battle.session / battle.modules / battle.aircraft / battle.matchmaking
```

`battle.wire.codec._adopt` imports `battle.wire.match` only when a hot reload adopts an old `Match` instance. `battle.wire.match` imports `battle.wire.codec` at load time. `battle.wire` must not be imported from `codec` at module level.

`solo_engine` depends only on itself. The gateway does not import it.

## Sessions

`sessions.state` imports `infrastructure.api.account_link` only. Domain code reads `session_state.LOGIN_STATE` and `session_state.CURRENT_BF_KEY` so a rebinding is visible across modules. `from sessions.state import LOGIN_STATE` would freeze the value and is not used.

## Rules

- No socket bind in `__init__.py`.
- No wildcard imports were added.
- `sys.path` is inserted only in `main.py`, `server/__main__.py`, `scripts/run_dns.py`, `scripts/run_configured.py`, and `tests/__init__.py`.
- Monkeypatches that used to assign `ros_server.load_accounts`, `ros_server.save_account`, `ros_server.athlete_method`, or `ros_server.asyncio.get_event_loop` now assign those names on `lobby.runtime`. `infrastructure.persistence.accounts` reads the replacements from `lobby.runtime` when that module is loaded.

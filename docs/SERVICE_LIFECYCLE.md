# Service lifecycle

`ServiceManager` starts services in registration order and, if one `start` raises, stops the ones that already started, in reverse order. `GatewayApplication.serve` always calls `stop_all` when the run ends.

## Order

| Order | Service | What it starts | Stop |
|------|---------|----------------|------|
| 1 | `http` | daemon thread, `start_http_server` (port 80) | drops the thread reference; the thread is a daemon |
| 2 | `https` | daemon thread, `start_https_server` (port 443) | same |
| 3 | `stub-8080` | daemon thread, unless `STUB_8080=off` | same |
| 4 | `registry` | API heartbeat thread when `GATEWAY_API_KEY` is set and `SERVER_HEARTBEAT` is not `off` | marks itself stopped; the heartbeat thread is the one `server_registry` already owned |
| 5 | `tcp` | `SharedListeners.start` → `start_tcp_gate` | cancels that task |
| 6 | `udp` | same `SharedListeners` object | second `stop` sees no task |

`start_tcp_gate` binds TCP and UDP on **20001** and **25000**. `UDPService.start` returns immediately when the task already exists, so the ports are bound once. `TCPService.task` is that task. `ServiceManager.wait` blocks on it.

DNS is not in this list. `start.cmd` runs `python -m network.dns.server` as a second process on port 53.

## Ports

| Name | Port | Protocol |
|------|------|----------|
| DNS | 53 | UDP, separate process |
| Gate | 20001 | TCP and UDP |
| Battle list / BaseApp | 25000 | TCP and UDP |
| HTTP | 80 | TCP |
| HTTPS | 443 | TCP |
| UniSDK stub | 8080 | TCP |

## Settings

`validate_settings` runs before any listener. `SOLO_BOT_COUNT` and `APPEARANCE_LOGIN_SEED` must be integers ≥ 0. `ROS_PC_IP` must not contain spaces. Invalid values raise `ConfigError` and do not bind.

## Working directory

`core.bootstrap.main` changes the working directory to `server/` before import of the gateway, matching the old `cd server` launch. New file IO goes through `core.paths`, which does not depend on that directory.

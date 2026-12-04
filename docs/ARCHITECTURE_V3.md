# Gateway architecture V3

The process that used to live in `server/ros_server.py` is now a package. `python main.py` and `python -m server` both call `core.bootstrap.main`. That function checks settings, then `services.launcher` builds one `GatewayApplication` and the service manager starts listeners in order.

Importing `server`, `core`, or `network` does not bind a socket. DNS stays a separate process (`python -m network.dns.server` or `scripts/run_dns.py`).

## Layout

| Path | Role |
|------|------|
| `main.py` | Process entry. Puts `server/` on `sys.path` once, then calls `core.bootstrap.main`. |
| `server/__main__.py` | Same start function for `python -m server`. |
| `server/core/` | Settings, path roots, container, application, lifecycle order. |
| `server/services/` | HTTP, HTTPS, SDK stub, registry heartbeat, and one shared TCP/UDP listener. |
| `server/network/udp/gateway.py` | `GateUDP`: datagram demux, session select, keepalive, `_send_bundle`. |
| `server/network/tcp/gate.py` | TCP gate connection log. Bound by the same `start_tcp_gate` task. |
| `server/network/dns/server.py` | Standalone DNS. |
| `server/network/http/server.py` | HTTP, HTTPS, and the port 8080 stub. |
| `server/protocol/athlete/handlers/requests.py` | Athlete request families. Looked up from `GateUDP` through `__getattr__`. |
| `server/lobby/runtime.py` | Account, outfit, mail, and entity-message helpers. |
| `server/sessions/state.py` | Active login globals (`LOGIN_STATE`, blowfish key, session list). |
| `server/modules/` | Economy, inventory, supply, shop, payments, season, mail, social, teams, ranking. |
| `server/battle/wire/` | ClientInterface encoding (`codec`) and `Match` state (`match`). |
| `server/solo_engine/` | Protocol-free simulation. The live client path does not import it. |
| `configs/` | Operator YAML. |
| `resources/` | Extract, portraits, and `real/` client files. |
| `runtime/` | Account JSON, captures, triggers, logs. |
| `secrets/` | Certificates, login private key, latest blowfish key file. |

## Request path

1. `start_tcp_gate` binds TCP and UDP on 20001 and 25000 in one coroutine.
2. `GateUDP.datagram_received` decrypts, selects the session, and demuxes login, battle, and lobby packets. That function's control flow is the previous `ros_server.GateUDP.datagram_received`.
3. Lobby Athlete calls go to `self._dispatch_athlete`, which is `AthleteHandlers._dispatch_athlete`. The handler reads wallet, depot, and outfit state through the gate object and sends bytes with `self._send_bundle`.
4. In-match messages still enter `battle.wire` and `battle.session`. Hot reload calls `battle.wire.reload_all()`.

## What is intentionally unchanged

Message ids, pickle protocol, reply order, ports, and the HTTP routes are the same code that was in `ros_server.py`. The startup trace (login bundle and Supply catalogue reply) matches the pre-move byte sizes. See `docs/REGRESSION_REPORT.md`.

## Not done in this pass

- The in-battle branch inside `datagram_received` is still inline. Moving it would edit that function at the same time as the dispatch move.
- `solo_engine` is not wired into the client match. It has no callers outside its own package. Folding it into `battle/` would change gameplay.
- The original Android client was not driven in LDPlayer during this change. That check is blocked on a device session.

# Regression report

Date: 2026-12-01. Interpreter: Python 3.12.10. No Android client was attached.

## Commands

```
python -m compileall -q server main.py scripts
python -m unittest discover -s tests -t .
python tools/startup_trace.py --no-supply
```

`compileall` exited 0. Unittest: **9 tests, OK**.

| Test | What it checks |
|------|----------------|
| `test_config` | `SOLO_BOT_COUNT=many` raises `ConfigError`. Defaults validate. |
| `test_lifecycle` | A failed `start` stops the service that already started. TCP and UDP share one listener task. |
| `test_paths` | Accounts resolve under `runtime/data`. Certs and the login key resolve under `secrets/`. Extract tables are under `resources/`, not `server/`. |
| `test_gateway_import` | Importing the UDP gateway and DNS module does not start http/tcp/udp threads. `requestRoomCountInfo` returns a non-empty reply from `AthleteHandlers`. |

## Login and Supply bytes

`tools/startup_trace.py --no-supply` builds the real handshake and hall bundles with network and account writes stubbed. Compared with a trace taken before `ros_server.py` was split:

| Bundle | Bytes before | Bytes after |
|--------|--------------|-------------|
| `resetEntities` + `createBasePlayer(Athlete)` | 4722 | 4722 |
| `onLogin` through `_lobby_data_calls` | 2765 | 2765 |
| Login stream total | 7487 | 7487 |
| `queryAvailableSupplement` cold | 14773 | 14773 |
| `queryAvailableSupplement` warm | 14773 | 14773 |
| `py(supplement_info())` median of 20 | 17090 | 17090 |
| Warm second login, create / lobby | 4722 / 2765 | 4722 / 2765 |

Athlete methods in the login and enterHall bundles: 40 calls, 33 distinct names, same repeated names (`onSyncSwitches` x3, `onSetSwitches` x6).

## Wire encoding

Before deleting `battle/wire.py`, these calls were snapshotted and compared after the package split:

- `debug_command("space0")`, `debug_command("leave 5")`, `debug_command("raw 0102")`
- `Match()` stage `ground`, `leave` false
- `die_call()` hex `bb0c0013270000ce0680027d71002e`
- `len(result_call(1, 10, 5, "A"))` == 432

The snapshot matched. `reload_all()` returned the `Match` class.

## Not verified

- Binding ports 80, 443, 53, 20001, or 25000 (those need a free machine and, for 53/80/443, elevation).
- A live login from the original client.
- Supply draw, depot, skin equip, season, shop, Solo, aircraft, landing, match result, or a second match on LDPlayer.
- Reconnect of a real UDP client.
- Persistence across a process restart beyond the file hash of the copied JSON.

Those items stay BLOCKED until a device session records them.

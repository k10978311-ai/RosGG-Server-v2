# Master test plan

Date: 2026-12-01. Server tree: Architecture V3 (`main.py`, `core.bootstrap`, `network.udp.gateway`).

## What this run executed

Automated tests on Windows, Python 3.12.10, no game client:

```
python -m unittest discover -s tests -t .
```

Result: **24 tests, OK**, 0.645 s.

`adb` and `ldconsole` are not on PATH. No LDPlayer session, no physical device, no 2-hour soak, and no live bind of ports 53, 80, 443, 20001, or 25000.

## Release decision

Not approved. The Android Solo loop (preparation, aircraft, fall, parachute, landing, combat, results, return to lobby) was not played. See `docs/qa/RELEASE_APPROVAL.md`.

## State names in this server

The wire match flow uses these stage names, in order: `waiting`, `aircraft`, `parachute`, `ground`, `results`, `lobby` (`battle/flow.py`). The legacy `Match` object uses `ground`, `spawned`, `plane`, `falling`, `parachute`, `landed`. Neither list uses the proposed labels `WORLD_LOADING` or `AIRCRAFT_BOARDING`. The matrix in `GAMEPLAY_STATE_MATRIX.md` maps the proposal onto these names.

`solo_engine` is a separate simulator. It is not what the Android client talks to. A 9-bot smoke tick of that simulator is reported separately and is not a client pass.

## Fix applied during QA

`modules.economy.transaction.settle` now ignores a second local call with the same `request_id` (no second charge, no second grant). Covered by `tests/unit/test_wallet.py`.

The live Supply handler still allocates a new request id per draw. Duplicate UDP payloads are dropped earlier by client-sequence dedupe inside `datagram_received`. That path was not re-tested against a client.

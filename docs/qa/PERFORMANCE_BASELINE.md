# Performance baseline

Measured 2026-12-01 on this Windows machine. Python 3.12.10. Single samples unless noted. Not a client frame trace.

## Supply catalogue

`tests/unit/test_supply.py` `test_catalog_blob_is_stable_and_under_100ms`

| Sample | Time | Bytes |
|--------|------|-------|
| Cold `catalog_blob` | 0.004 ms | 14743 |
| Warm `catalog_blob` | 0.001 ms | 14743 |

The proposed 100 ms cached-Supply target is met for this in-process call. It is not the time a phone spends opening the Supply UI.

## solo_engine tick

`tests/performance/test_tick_budget.py`. Config: 1 human, 9 bots, seed 1, 20 steps at 50 ms of simulated time. Phase after the steps: `PREPARATION`.

| Metric | Value | 20 Hz budget |
|--------|-------|----------------|
| P95 step | 0.204 ms | 50 ms |
| Max step | 6.330 ms | 50 ms |

This process is not the UDP gate. Bot counts 29, 59, and 119 were not run.

## Login bundle (previous architecture pass, not re-run here)

| Step | Time | Bytes |
|------|------|-------|
| createBasePlayer | 242.242 ms | 4722 |
| Lobby bundle | 122.574 ms | 2765 |
| Warm second create / lobby | 101.556 ms / 3.194 ms | 4722 / 2765 |

## Not measured

Server CPU while the gate is up, server RAM over time, API latency, database latency, packet loss, and every client FPS number.

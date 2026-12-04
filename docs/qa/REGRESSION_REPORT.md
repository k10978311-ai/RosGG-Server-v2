# QA regression report

Command:

```
python -m unittest discover -s tests -t .
```

Python 3.12.10. **24 passed, 0 failed, 0 errors**, 0.645 s.

New coverage in this pass:

| Test | Area |
|------|------|
| `tests/test_architecture.py` | Entry function, imports, missing `ros_server.py`, health paths |
| `tests/gameplay/test_match_flow.py` | Forward-only stages; aircraft timeout does not skip |
| `tests/unit/test_wallet.py` | Overdraft; request-id replay |
| `tests/unit/test_supply.py` | Unknown box; prize replay; catalogue timing |
| `tests/unit/test_analytics.py` | Bounded buffer; secret fields dropped |
| `tests/integration/test_persistence.py` | Temp JSON store; live accounts file parses |
| `tests/performance/test_tick_budget.py` | solo_engine 9-bot smoke |

Earlier architecture tests still in the same run: config validation, service rollback, shared listeners, resource paths, room-count reply.

Not in this suite: socket bind, Android client, ten Solo matches, two-hour soak, FPS.

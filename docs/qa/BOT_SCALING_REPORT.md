# Bot scaling report

## What ran

`solo_engine.engine.SoloEngine`, which the Android gateway does not call.

| Humans | Bots | Matches | Ticks | P95 step | Max step | Phase after 1 s |
|--------|------|---------|-------|----------|----------|-----------------|
| 1 | 9 | 1 | 20 | 0.173 ms | 6.012 ms | PREPARATION |
| 1 | 29 | 1 | 10 | 0.341 ms | 6.313 ms | PREPARATION |
| 1 | 59 | 1 | 10 | 0.560 ms | 1.041 ms | PREPARATION |
| 1 | 119 | 1 | 10 | 1.307 ms | 2.308 ms | PREPARATION |

The 50 ms budget at 20 Hz was not exceeded on this smoke. The first step dominated the max (6.330 ms).

## What did not run

| Scenario | Humans | Bots | Matches | Result |
|----------|--------|------|---------|--------|
| Concurrent | 1 | 59 | 5 | Not run |
| Stress | 1 | 119 | 10 | Not run |
| Wire-match bots (`battle/modules/bots.py`) | — | — | — | Not run against a client |

Single-match bot counts 29, 59, and 119 were timed for 10 ticks. All stayed under the 50 ms budget. Do not read these figures as the cost of the UDP match.

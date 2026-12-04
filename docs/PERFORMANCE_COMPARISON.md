# Performance comparison

One offline process each, `tools/startup_trace.py --no-supply`, Python 3.12.10, same environment defaults as `config.cmd` (`SWITCH_TO=athlete`, `FRAG_BODY=700`, API key cleared). This is not a load test and not a client frame-time measurement. Cold times include the first parse of entity defs.

## Login stream

| Step | Before (ms) | After (ms) | Bytes (both) |
|------|-------------|------------|--------------|
| `createBasePlayer(Athlete)` | 281.382 | 242.242 | 4722 |
| `onLogin` .. `_lobby_data_calls` | 138.126 | 122.574 | 2765 |
| Total login stream | 419.508 | 364.817 | 7487 |

## Second login in the same process (defs and JSON already loaded)

| Step | Before (ms) | After (ms) | Bytes (both) |
|------|-------------|------------|--------------|
| `createBasePlayer(Athlete)` | 120.056 | 101.556 | 4722 |
| `onLogin` .. `_lobby_data_calls` | 4.578 | 3.194 | 2765 |

## Supply reply build

| Step | Before (ms) | After (ms) | Bytes (both) |
|------|-------------|------------|--------------|
| `queryAvailableSupplement` cold | 0.187 | 0.186 | 14773 |
| `queryAvailableSupplement` warm | 0.106 | 0.104 | 14773 |
| `py(supplement_info())` median of 20 | 0.109 | 0.103 | 17090 |

The byte columns are identical. The time columns are single samples. They show the split did not add a visible cost on this path. They are not a claim that the live server is faster.

No client FPS, UDP resend rate, or match tick time was measured.

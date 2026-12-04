# Performance comparison

No device FPS was taken before or after this cleanup. This pass did not change the match tick loop, the Supply catalog cache, or the UDP read path except to stop a ticket balance from being raised on supply sync.

| Check | Before this pass | After this pass | Notes |
|---|---|---|---|
| Unit suite | 24 passed earlier the same day, then 26 with jump tests | 28 passed, 0.802 s | Two new default tests |
| Supply catalog | Cold about 0.004 ms, 14743 bytes | Cold 0.003 ms, warm 0.001 ms, 14743 bytes | Same catalog |
| `solo_engine` 9 bots | P95 about 0.17–0.20 ms, max about 6 ms | P95 0.199 ms, max 6.291 ms | Offline simulator, not the phone |
| Phone frame rate | Not measured | Not measured | Cannot be compared |
| Login delay | Account API timeouts blocked the UDP thread | Unchanged in the already-running process | The skip-after-failure behavior is already in that process from the earlier login fix |

The running gateway was not recycled, so these numbers are from the test process only. They do not describe the phone.

# Bug tracker

No automated test failed in this run. There is no open P0 or P1 with a reproduction. Client gameplay is blocked, not closed.

| ID | Severity | Status | Expected | Actual | Owner |
|----|----------|--------|----------|--------|-------|
| BUG-001 | P2 | Fixed earlier this QA pass, unit-tested | A second local `settle` with the same `request_id` does not charge or grant again | It used to apply the charge again | `modules/economy/transaction.py` |
| BUG-004 | P1 | Fixed, unit-tested | Leaving the plane sends pose `POSE_FALL` | `battle.wire` omitted tuple constants, so `JumpModule._leave_plane` raised `AttributeError` | `battle/wire` |
| BUG-002 | — | Partial | Listeners start and stop on Windows | Windows: main.py bound 80, 443, 8080, 20001, 25000 and DNS bound UDP 53. `stop.cmd` released them. Linux was not run | Linux host |
| BUG-003 | — | Blocked | Solo match on the Note10+ completes | Phone `R3CM90BCXGJ` has `com.netease.chiji` 1.610637.617289 and address 192.168.180.23. Ping and TCP 80 to 192.168.180.137 timed out. Game was on the launcher, not started | Phone path or firewall |

## BUG-001 notes

`tests/unit/test_wallet.py` starts at 100 diamonds, settles 30 twice with request id `qa-draw-1`, and expects balance 70 and a single owned id.

The Supply handler still creates a new request id for each draw call. A repeated UDP packet is supposed to be ignored by the client-sequence check in `datagram_received`. That check was not replayed against a client here.

## Not filed

Aircraft timeout, falling through the map, Supply black screen, and depot freeze were not reproduced. They stay open questions, not fixed and not marked passed.

# Release approval

**Not approved.**

| Gate | Required | This pass |
|------|----------|-----------|
| Unresolved P0 | 0 | None reproduced. Client crashes were not looked for. |
| Unresolved P1 | 0 | Jump `POSE_FALL` crash is fixed in code and unit-tested. It was not played on the phone. |
| Windows listeners | Start and stop | Pass. `main.py` and DNS bound, then `stop.cmd` released the ports. |
| Linux listeners | Start and stop | Not run |
| Client compatibility | Phone reaches the PC and plays | Phone is attached with package 1.610637.617289. TCP 80 to the PC timed out. |
| Core gameplay transitions | 100% | Only the in-process stage machine was checked. |
| Economy consistency | 100% | Local overdraft and one request id passed. Shop, mail, and VIP did not. |
| 10 consecutive Solo matches | Yes | Not run |
| 2-hour soak | Yes | Not run |
| FPS regression | No unexplained drop | FPS not measured |
| Memory growth | No unbounded growth | Not measured on a running gate |
| Account data loss | 0 | Live file still parses. No played session was saved and reloaded. |
| Duplicate match rewards | 0 | No finished match |

## Human blocker

Install is already on the Note10+. The blocker is the path from the phone (192.168.180.23) to the PC (192.168.180.137): ping was lost and TCP 80 timed out. After that path works, start the gateway with `start.cmd` and play one Solo match through the lobby return.

Automated suite to re-run after any fix:

```
python -m unittest discover -s tests -t .
```

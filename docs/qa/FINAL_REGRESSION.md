# Final regression

The live gateway process was **not** restarted. It was started before these defaults changed, and a phone session was on that process. Restarting it would drop that session. The checks below used a separate Python process.

## Done

| Step | Result |
|---|---|
| Automated suite | 28 tests, 0 failures, 0.802 s |
| Normal defaults | `ROS_ENV=normal`, seed `1:10000`, tickets 0, Brave Book pass off, `UNLOCK_ALL` off, test account name empty |
| Explicit seed still honored | `ATHLETE_SEED_CURRENCY=1:10000,2:1000` still parses |
| Aircraft timeout | Does not skip to the ground |
| Jump force-drop | Enters parachute |
| Wallet | Overdraft refused. Same `request_id` does not charge twice |
| Supply catalog | 14743 bytes; cold 0.003 ms, warm 0.001 ms |
| `solo_engine` smoke | 9 bots, preparation, P95 0.199 ms, max 6.291 ms. Not the phone match |
| Backup | 4 data files copied. No deletes |

## Not done

| Step | Result |
|---|---|
| Fresh QA account on the phone | Not created. Could not mark a numeric id as disposable |
| Full Solo match, second match, restart persistence | UNVERIFIED. No device match in this pass |
| Supply, Depot, Workshop on the phone | UNVERIFIED |
| Remove the temporary QA account | Not created, so nothing to remove |
| Client FPS | Not measured. No `gfxinfo` / Perfetto sample |

`validate-defaults` in a bare process reports `GATEWAY_PRIVATE_TOPUP=off` because that process did not load `config.cmd`. Starting with `config.cmd` still enables the sandbox top-up on purpose.

Resource warnings from `bwdefs.py` leaving files open are the pre-existing ones. They did not fail a test.

# Function status

Client build `1.610637.617289`. The 2026-12-02 battle rescore is **65.0 / 109** on the server and **0 / 109** on a device. Detail: `docs/engineering/reviews/PLAYER_FUNCTION_CHECKLIST_QA.md`. Gateway pytest the same day: **1776 passed**, 60.45 s.

`adb` was not on PATH, so the phone rows below are unchanged.

| Function | Status | Evidence |
|---|---|---|
| RoS Dev account login through the private server | WORKING | Phone reached the lobby as the saved player, with PLAY then the hall and START |
| Rules of Survival (stock icon) account login | BROKEN | Same phone: UniSDK `LoginCallback-onFailure` code 1002, certificate trust anchor missing |
| Guest SDK forge when the official SDK is dead | WORKING | Required for RoS Dev; HTTP forge is still on the login path |
| New-account character screen | UNVERIFIED | Code sends `showSelectCharacter` when no name is saved. This session used an existing player |
| Default appearance / starter outfit | PARTIAL | Hero ids 10002/10006 are client-derived. `STARTER_WEAR_*=off` leaves a bare hero. Official owned starter set is not evidenced |
| Lobby initialization | WORKING | Phone loaded `scene\hall\hall.scn` and showed the lobby |
| Profile and statistics | UNVERIFIED | Handlers exist. Not opened on the phone in this pass |
| Depot and inventory | UNVERIFIED | Not opened on the phone |
| Clothes, firearm, vehicle skins | UNVERIFIED | Not opened. `UNLOCK_ALL` stays off |
| Workshop upgrades | UNVERIFIED | Compound planner exists. Not played |
| Supply and Lucky Draw | PARTIAL | Catalog builds (14743 bytes, under 1 ms in tests). Draw is uniform random. Official weights and pity are not in this repo |
| Shop purchases | PARTIAL | Mall buy charges through `settle` or fails. Not purchased on the phone |
| Season and events | PARTIAL | Season id 21 is the client calendar window used by this server. Mission rows are stubs. Task-reward success is no longer returned for unfinished tasks |
| VIP | PARTIAL | Defaults are level 0. Not opened on the phone |
| Mail and rewards | PARTIAL | Local mailbox works in code. New mail files no longer include the comeback item gift. The existing mail file was not rewritten |
| Friends and teams | UNVERIFIED | Not opened |
| Solo matchmaking through the aircraft | WORKING | 2026-12-01 phone: START entered map 700, prep island countdown, then the aircraft with the jump button. 1 human + 9 bots. No test trigger file ran |
| Parachute, landing, combat, results | UNVERIFIED | The round was still in the air when checked. Jump was not pressed |
| Movement, physics, weapons, loot, combat | UNVERIFIED | Ammo consumption is finite in code. No device fight |
| Bot AI | PARTIAL | `solo_engine` 9 bots, preparation phase, P95 0.199 ms. That simulator is not the Android match |
| Vehicles and safe zone | UNVERIFIED | Not played |
| Match results | UNVERIFIED | Not played |
| Real-money payments | UNIMPLEMENTED | Sandbox top-up is explicit in `config.cmd` (`GATEWAY_PRIVATE_TOPUP=on`). Receipts are not accepted |
| Linked FastAPI account API | UNVERIFIED | Calls time out; local accounts are used |

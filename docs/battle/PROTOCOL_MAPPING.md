# Protocol mapping

Sources: `LOBBY_FINDINGS.md`, `battle/requests.py`, `battle/wire/codec.py`. Unlisted methods are not invented here.

## Session

| Client | Server reply | Where |
|---|---|---|
| Athlete `createHallTeam` mode 4 | `onEnterHallTeam` solo | lobby handlers |
| Athlete `matchBattleGround` | ENTERING, then `resetEntities` + BattleGroundAvatar | `_enter_battle` |
| Create | `createBasePlayer` + `createCellPlayer`, characterType from the account hero, gender from `hero_gender` | `lobby/runtime.py` |

## Position and camera

| Client | Meaning | Server |
|---|---|---|
| BaseAppExt msg 2 | `avatarUpdateImplicit`, xyz float32 at 0, yaw at 12. Longer than 24 bytes still carries xyz. | `position_sync.try_sync_implicit` after `client_ready` |
| `switchOperateMode` INT32, msgid 0xBC sub 0xFC | Current camera mode, repeated every position packet | Store it. Reply `onSwitchOperateMode` + `onPushOrPullCamera` only when the mode changes and the player lifecycle is GROUND. |

Distances used when a ground change is answered: mode 0 = 20, 1 = 40, 2 = 70, 3 = 0 (first person). This table is the gateway mapping, not a captured client enum.

## Aircraft

| Step | Properties | Evidence |
|---|---|---|
| Space | BattleGroundSpace, mapID 700, gameStatus 1 (prepare), circleStage 0 | Verified earlier on device |
| Plane | Plane entity 20002, then avatar `planeID` | `getOnPlane` only works after the plane has loaded |
| Jump | `requestGetOffPlane` | planeID 0, forcedPosition at the plane, fallPhase 2, battleState parachute, flightStage 1, pose 5 |
| Fall | Height fraction of the drop | 2% fallPhase 3, 60% fallPhase 4, 95% fallPhase 5 |
| Land | Position still after a long fall | fallPhase 0, flightStage 2, hasLanded 1, pose 0 |

`fallPhase` 5 from the server changes the HUD. The canopy opens when the client sends `changeFallPhase(5)`.

## Loot and combat

| Call | Reply |
|---|---|
| `DtsProp.tryPickUp` | `leaveAoI`, then gun slot or `onAddDtsItem`, then `onPickUpPropEntity` |
| Gun pickup | `dtsWeaponN`, `dtsCurWeapon`, `onWearDtsWeapon`, magazine fill, 90 reserve of the gun's ammo id |
| Helmet / vest | `dtsHelmet` or vest property, `onWearDtsSafetyGear` |
| `reload` / `reloadSucceed` | Magazine fill. `reloadSucceed` does not spend the reserve a second time. |
| Shot | Weapon table, range, magazine. Helmet and vest reduce damage. A killing hit on the ground downs at 1 HP. Fall and zone damage kill outright. |

## Results

Death sets observer state. With no living teammate the client receives `onNoTeammateToObserve`. Last player records one win and opens the result screen. Settlement is guarded so a second end does not grant the reward again.

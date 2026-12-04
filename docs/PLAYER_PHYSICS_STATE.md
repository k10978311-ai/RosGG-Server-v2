# Player physics state

The server does not simulate walking. The client moves the body and reports position. The server records that position and chooses the flight state.

| Phase | fallPhase | flightStage | battleState | planeID | pose |
|---|---|---|---|---|---|
| Preparation island | 0 NORMAL | unchanged | 0 Normal | 0 | 0 stand. Ground controller, normal gravity. |
| On aircraft | 2 CAN_FALL (passenger, not a skydive) | 0 Launch then 1 Fly | 0 | plane id | The body is attached to the plane. No independent fall. |
| Flight | 2 | 1 Fly | 0 | plane id | — |
| Jump | 2, then 3 at 2% of the drop | 1 | 4 Parachute | 0 | 5 fall |
| Canopy | 4 at 60%, 5 at 95% or when the client sends `changeFallPhase(5)` | 1 | 4 | 0 | fall |
| Landed | 0 | 2 Ground | 0 | 0 | 0 stand |

Gravity and collision stay on the client. `fallPhase` 3 at the jump makes the client ignore terrain until a later phase, which is why the phase is stepped by height instead of being left at 3 for the whole drop.

While `planeID` is set, ground jump, crouch, and sprint are not the active controls. The jump button is `requestGetOffPlane`, and it is accepted only while `inJumpArea` is on.

A killing shot on the ground downs the player at 1 HP. Fall damage and zone damage still kill outright.

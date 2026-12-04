# Aircraft protocol

Evidence: `LOBBY_FINDINGS.md` updates 21, 22, and 25. No new message ids.

| Step | Message | When |
|---|---|---|
| Space | `createEntity` BattleGroundSpace, `gameStatus` 1 PREPARE, `planeEntityIDs` empty | Match start, player on the island |
| Plane | `createEntity` Plane, client type from the def, `mode` 1 (PEOPLE, the transport jet), `movePath`, `moveSpeed` 500 | End of warmup, before the player is attached |
| List | `planeEntityIDs` = [plane id], `getOnPlaneTime` | Same burst as the Plane create |
| Board | `planeID` 0 then plane id, `leftPlayerNumOnPlane`, `fallPhase` 2 CAN_FALL, `flightStage` 0 Launch, space `gameStatus` 2 BEFORE_FIGHT | `BOARD_DELAY` (3 s) later, one burst |
| Move | ClientInterface `detailedPosition` 0x58 along the route at y 19300 | Every flight tick. `movePath` alone does not move the plane. |
| Jump window | Plane `inJumpArea` 1 then 0 | 10–90% of the flight phase |
| Leave | `planeID` 0, `forcedPosition` at the plane, `battleState` parachute, `flightStage` 1, pose fall | `requestGetOffPlane` while `inJumpArea`, or force-drop at the end of the window |

`planeID` during the loading screen does not board the player. It is held until a position report is in the world.

The aircraft resource is the client's Plane entity with `mode` 1. No separate resource id is sent.

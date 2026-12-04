# Match flow bug

## What the phone showed

Solo starts. The preparation island, the character, the HUD, and "Starting in N s" are correct. When that countdown ends, the character is in the air on a blue background. There is no aircraft, no parachute, and the ground controls are gone.

## Root cause

Two server messages left the island before the player was attached to a plane.

1. `BattleGroundSpace` was created with `planeEntityIDs` set to the future plane id. The Plane entity was not created until the warmup ended. The client was told a plane existed during the whole countdown.

2. At the end of warmup, `gameStatus` was set to BEFORE_FIGHT and `flightStage` was set to Launch in the same moment the Plane entity was created. `planeID` was held for `BOARD_DELAY` (3 s) so the model could load. BEFORE_FIGHT removes the preparation banner. Launch without `planeID` is not "on the aircraft". The client spends that gap in an empty sky.

The countdown number is the client's `PREPARE_TIME` measured from `gameStageStartTime` against `setGameTime`. It used to be set to the warmup only. `planeID` is sent `BOARD_DELAY` (3 s) after the plane is created, so the label hit 0 while the player was still unattached. `gameStageStartTime` now covers warmup plus that delay, so the label hits 0 in the same burst as `planeID`.

## Fix

- The space is created with an empty `planeEntityIDs` list.
- The Plane entity is still created at the end of warmup, and `planeEntityIDs` is filled then.
- `flightStage` Launch, `fallPhase` CAN_FALL, `planeID`, and `gameStatus` BEFORE_FIGHT are sent together in the boarding burst, after the 3 s load delay.
- Until that burst, the player stays on the island: `planeID` 0, `fallPhase` 0, game status PREPARE.

## Files

- `server/battle/world/space.py`
- `server/battle/aircraft/plane.py`
- `tests/compatibility/gateway/space/test_space_module.py`
- `tests/compatibility/gateway/plane/test_plane_module.py`

## Not the cause

The jump button's force-drop runs only after the flight window. It is not what happens when the preparation countdown ends. Landing does not teleport the player to hide this state.

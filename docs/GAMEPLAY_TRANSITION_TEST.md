# Gameplay transition test

## Automated

`pytest tests/compatibility/gateway/plane/test_plane_module.py tests/compatibility/gateway/space/test_space_module.py`

21 passed after this fix.

The space test checks that boarding alone does not set `gameStatus` BEFORE_FIGHT. `mark_before_fight` does. The plane test checks that the create burst has the Plane entity and `planeEntityIDs`, and that `planeID`, `fallPhase` 2, and `flightStage` Launch arrive together after `BOARD_DELAY`.

## Phone

Not replayed after this restart. The matches earlier on 2026-12-02 did show the aircraft when boarding completed (plane model, "9 Onboard", jump button). The failure this note describes is the gap before that burst: countdown cleared, no `planeID`, blue sky.

## What to watch on the next Solo

1. Island, character, "Starting in N s", ground controls.
2. The banner stays until the plane is assigned. It must not go to a blue fall while `planeID` is still 0.
3. Plane model, onboard count, parachute choice, jump button.
4. A manual jump, then the island visible in freefall, then canopy, then ground controls.

Five repeats were not run. One phone match after this gateway restart is the next check.

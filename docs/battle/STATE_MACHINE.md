# Match state machine

`battle/flow.py` is the only stage controller. Stages move forward only.

```
waiting -> aircraft -> parachute -> ground -> results -> lobby
```

| Stage | Starts | Ends | Phone evidence 2026-12-02 |
|---|---|---|---|
| waiting | Timeline warmup (30 s). Island stand: hp 99/100, planeID 0, pose stand. | Boarding phase | Character visible behind the camera. Countdown on screen. `camera angle mode=1 stored`. |
| aircraft | Plane create, then `planeID` after the plane exists. | Jump button, or force-drop at the end of the jump window | Plane model, "9 Onboard", parachute / paraglider, jump button. Boarded on try 1. |
| parachute | `requestGetOffPlane` while `inJumpArea`. `planeID` 0, `fallPhase` 2, `battleState` parachute, `flightStage` fly, pose fall. | Position reports stop falling after a long drop | Previous match: 162 km/h, terrain visible, fallPhase 3 then 4 then 5. |
| ground | `fallPhase` 0, `flightStage` 2, `hasLanded`, pose stand. Zone enters FIGHT. Landing loot pile spawns. | Death, last player, or quit | Previous match: ground HUD, Nearby list, gun pickup. |
| results | `results/end_match.py` | Exit / Next, else `RESULTS_LOBBY_DELAY` (60 s) | Server result path is coded. A full result panel was not played in this session. |
| lobby | Return to the hall | — | Lobby loads for account ghhx after a gateway restart. |

Timeline lengths in `data/timeline.json` are gateway values, not original RoS times: warmup 30 s, boarding 6 s, flight 85 s. The jump window is 10–90% of the flight.

`FLIGHT_AUTO_RELEASE` defaults off. The player leaves the plane by the jump button. A player still aboard at the end of the window is force-dropped. That drop is the original "still on the plane" rule, not a debug teleport.

`forcedPosition` is used for the jump release (the evidenced leave-plane reply) and for the dev `tp` / `fpos` trigger file. The trigger file is not on the normal path.

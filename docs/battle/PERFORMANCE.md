# Performance

Numbers below are from this workspace, not from a frame-time capture of the phone.

## Server

The match does not run a fixed simulation tick for the human. The client simulates walking and falling and sends position reports. The server applies those reports, steps fall phase, zone damage, and bot behavior on the session scheduler.

`diagnostics/tick_profiler.py` can record handler time. It is not wired into the normal packet loop, so it does not add cost during a match.

Gateway tests are in-process. They do not measure the phone frame rate. Do not report a Python test duration as client FPS.

## Client

No `dumpsys gfxinfo` capture was taken in this session. `adb` can see the Note10+. A later pass can reset gfxinfo, play one minute on the ground, and dump framestats. That number is the client frame time. It is not the server tick.

## What already costs the phone

| Source | Effect | Current guard |
|---|---|---|
| Camera reply on every position packet | Thousands of `onPushOrPullCamera` per minute, and a detached view | Repeat mode is ignored. Prep and air do not pull the camera. |
| LandCar create with model id 1 | `prerequisiteReady` error every frame, movement frozen | `WORLD_VEHICLES` off |
| Robot create stream | Native crash after the 9 creates | `BOT_CLIENT_ENTITIES` off |
| Large supply catalog at login | Stuck PLAY spinner | `SUPPLY_CATALOG_AT_LOGIN` off |

## Bot budget

Nine server-side bots is the Stage C cap in `solo_fill.json`. Raising it multiplies behavior steps. Measure one match at 9 before any increase.

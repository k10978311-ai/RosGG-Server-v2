# FPS analysis

No frame times were collected.

`adb` is not on PATH. `ldconsole` is not on PATH. The Android package was not started, so `dumpsys gfxinfo`, Perfetto, and SurfaceFlinger were not used.

The 60 FPS and 30 FPS figures in the QA brief are targets. They are not results.

| Phase | Average FPS | 1% low | P95 frame time | P99 frame time |
|-------|-------------|--------|----------------|----------------|
| Lobby | not measured | not measured | not measured | not measured |
| Supply | not measured | not measured | not measured | not measured |
| Depot | not measured | not measured | not measured | not measured |
| Preparation | not measured | not measured | not measured | not measured |
| Aircraft | not measured | not measured | not measured | not measured |
| Free fall | not measured | not measured | not measured | not measured |
| Combat | not measured | not measured | not measured | not measured |

A 60 FPS budget is 16.67 ms per frame. That number is arithmetic, not a measurement from this game.

The Python server cannot see the APK frame rate. A later pass needs a device or LDPlayer, `adb`, and a frame-timing tool. `gfxinfo` alone may miss the native 3D path.

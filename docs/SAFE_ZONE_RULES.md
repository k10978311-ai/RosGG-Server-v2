# Safe Zone Rules

**Module:** `battle/modules/zone.py`  
**Status:** IMPLEMENTED (device polish pending) — timings/radii/DPS are gateway-configured, not original NetEase tables unless later verified.

Server owns: phase list, wait/shrink timers, blue/white circles, poison DPS, minimap property updates, fatal → `apply_zone_fatal`.

Humans and bots must share the same zone rules; bot AI movement into the circle is still **MISSING**.

See [GAMEPLAY_AUDIT.md](GAMEPLAY_AUDIT.md).

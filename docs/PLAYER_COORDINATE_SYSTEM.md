# Player coordinates

The client is Y-up. Position reports (BaseAppExt message 2) are three little-endian float32 values, x, y, z, at offset 0. Yaw is the float at offset 12. Reports longer than 24 bytes still use that layout.

Map 700 uses the same units as the client. One unit is about 10 cm. The play box used by the gateway is about -20000 to 20000 on x and z. Aircraft altitude is y 19300 (`FLIGHT_START`). Island ground under the warm-up spawn is near y -950 to -980. A landed player in the matches on 2026-12-02 was near y -879 and y -1005.

`gameStageStartTime` is a float in `BigWorld.serverTime`. That clock is `setGameTime` ticks / 10 + 1, and the ticks start when the battle avatar is created. The "Starting in N s" label is the client's `PREPARE_TIME` minus time since `gameStageStartTime`. It is not the server warmup number.

Non-finite coordinates are rejected in `position_sync`. The jump release uses the plane's current position, not a fixed ground point. The timed landing teleport is only the fallback when position reports stop.

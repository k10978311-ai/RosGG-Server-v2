# Client compatibility

The original Android client was not connected during this QA pass.

| Check | Result |
|-------|--------|
| adb | `%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe`. Not on PATH. |
| Device | `R3CM90BCXGJ`, SM-N976N, product d2x |
| Package | `com.netease.chiji` versionName 1.610637.617289, plus `com.netease.chiji.dev` |
| Foreground | Samsung launcher, not the game |
| Reach PC 192.168.180.137 | Ping 2/2 lost. TCP port 80 from the phone timed out |
| ldconsole | Not installed |
| Solo match | Not run |

Offline substitutes that did run:

- `test_room_count_reply_uses_the_handler` builds one lobby reply without a socket.
- The earlier `tools/startup_trace.py --no-supply` run (architecture pass) matched login-bundle sizes: create-player 4722 bytes, lobby bundle 2765 bytes, Supply reply 14773 bytes. That trace was not repeated in this QA pass.
- `battle.wire` still imports after the package split. A client was not shown those bytes.

Do not treat the offline trace as a phone pass.

# v006_2026-11-29_dev-package

- **Built:** 2026-11-29 01:04
- **From:** v003 (phone-trustall, MD5 `b20724c7`, pulled from the Note10+)
- **Original file:** `ros_dev_unsigned-aligned-debugSigned.apk`
- **MD5:** `81c94f6a4d9347d09b02f9c1acc7c53e`
- **Changes:** Package renamed to com.netease.chiji.dev (label RoS Dev) with client/apk_build/rename_package.py, so it installs next to the normal client
- **Installed on:** Note10+ (SM-N976N), 2026-11-29, next to `com.netease.chiji` (v003)

## Why

One phone, two clients: **RoS Dev** (`com.netease.chiji.dev`) for development against the gateway on the PC,
and the normal package (`com.netease.chiji`) for the online build. Each has its own OBB copy, game data,
guest account and settings.

## Build

```powershell
java -jar apktool.jar d v003.apk -o dec
python -I client\apk_build\rename_package.py dec dev "RoS Dev"
java -jar apktool.jar b dec -o ros_dev_unsigned.apk
.\client\patch_tools\sign_apk.ps1 -Unsigned ros_dev_unsigned.apk
```

apktool 3.0.3. Rebuilding from the script output gives the same 1676 APK entries (CRC) as this build.
`rename_package.py` here is a copy of `client/apk_build/rename_package.py`.

## Install next to the normal client

It does not replace `com.netease.chiji`. The package needs its own OBB files (renamed) and login key:

```powershell
adb install game.apk
adb shell "D=/sdcard/Android/obb/com.netease.chiji.dev; mkdir -p $D; cp /sdcard/Android/obb/com.netease.chiji/main.1227927.com.netease.chiji.obb $D/main.1227927.com.netease.chiji.dev.obb; cp /sdcard/Android/obb/com.netease.chiji/patch.1227927.com.netease.chiji.obb $D/patch.1227927.com.netease.chiji.dev.obb"
adb shell "S=/storage/emulated/0/Android/data/com.netease.chiji/files; D=/storage/emulated/0/Android/data/com.netease.chiji.dev/files; mkdir -p $D; cp -r $S/. $D/; rm -f $D/netease/h45na/res/entities/Account.nxs"
```

The second command copies the updated game resources (about 1 GB, the 2.0 login art) and `loginapp.pubkey`,
and drops `Account.nxs` so RoS Dev makes its own guest account. Without the resource copy the client starts
with the original art; without `loginapp.pubkey` the gateway login fails. About 4.8 GB more storage.

## Verified on the Note10+ (2026-11-29)

- Both packages installed at the same time (`pm list packages`).
- RoS Dev starts, loads the OBB, runs the SDK init against the gateway, guest login, new account
  `gw_<uid>` on RoS_Server, character screen. Lobby and match not tested yet.
- Not checked: Facebook / Google login, push messages (their provider and permission names changed).

## Not covered

`client/scripts/*.ps1` (`adb_common.ps1` `$RosPackage`) still drive `com.netease.chiji` only.

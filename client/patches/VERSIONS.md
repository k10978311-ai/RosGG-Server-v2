# Patch versions (base: RoS 1.610637.617289)

| Ver | Date | Name | From | Changes | MD5 |
|---|---|---|---|---|---|
| v001 | 2026-11-15 | lan-hosts | base | Same-length host swap to .lan test hosts | `970db572` |
| v002 | 2026-11-18 | rebuild | base | apktool rebuild of the .lan build | `b32337fa` |
| v003 | 2026-11-18 | phone-trustall | v002 | TrustAll smali + network_security_config (phone trusts test CA) | `b20724c7` |
| v004 | 2026-11-18 | new-icon | v003 | New launcher icon | `1574973a` |
| v005 | 2026-11-18 | vokdev-public | .lan build | Hosts rewritten to *.vokdev.com (public build, = RosGG.apk) | `53bd4999` |
| v006 | 2026-11-29 | dev-package | v003 | Package renamed to com.netease.chiji.dev (label RoS Dev) with client/apk_build/rename_package.py, so it installs next to the normal client | `81c94f6a` |

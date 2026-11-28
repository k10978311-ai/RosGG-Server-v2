"""Give an apktool-decoded game tree its own package name, so it installs next to the normal client.

  python -I rename_package.py <decoded_dir> [suffix=dev] [label="RoS Dev"]

Android allows one app per package name. This turns com.netease.chiji into com.netease.chiji.<suffix>:
  - <manifest package=...>          (the Java classes keep their com.netease.chiji.* names; the manifest
                                     has no relative ".Class" names, checked below)
  - every content provider authority com.netease.chiji.X -> com.netease.chiji.<suffix>.X, and the
    Facebook provider authority gets ".<suffix>" (two installs may not share an authority)
  - the signature permission com.netease.chiji.permission.C2D_MESSAGE and the GCM <category>
  - the same permission string in smali/com/netease/chiji/Manifest$permission.smali
  - the launcher label (res/values/strings.xml app_name), so the two icons can be told apart

The native libraries and assets do not contain the package name (checked on 1.610637.617289): the
game builds its OBB and data paths from the running package. After install, the new package needs
its own copies of the OBB files, renamed for the package:
  /sdcard/Android/obb/com.netease.chiji.<suffix>/main.1227927.com.netease.chiji.<suffix>.obb (and patch.)
and loginapp.pubkey under Android/data/com.netease.chiji.<suffix>/files/netease/h45na/res/entities/.
"""
import os
import re
import sys

OLD = "com.netease.chiji"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    root = sys.argv[1]
    suffix = sys.argv[2] if len(sys.argv) > 2 else "dev"
    label = sys.argv[3] if len(sys.argv) > 3 else f"RoS {suffix.capitalize()}"
    if not re.fullmatch(r"[a-z][a-z0-9_]*", suffix):
        sys.exit(f"bad suffix {suffix!r}: lowercase letters, digits and _ only")
    new = f"{OLD}.{suffix}"

    path = os.path.join(root, "AndroidManifest.xml")
    text = open(path, encoding="utf-8", newline="").read()
    if f'package="{new}"' in text:
        sys.exit(f"{path} already uses {new}")
    relative = re.findall(r'android:name="\.[^"]*"', text)
    if relative:
        sys.exit(f"relative class names would move with the package: {relative[:5]}")
    rules = [
        (f' package="{OLD}"', f' package="{new}"'),
        (f'android:authorities="{OLD}.', f'android:authorities="{new}.'),
        (f'"{OLD}.permission.C2D_MESSAGE"', f'"{new}.permission.C2D_MESSAGE"'),
        (f'<category android:name="{OLD}"/>', f'<category android:name="{new}"/>'),
    ]
    for old, rep in rules:
        n = text.count(old)
        text = text.replace(old, rep)
        print(f"[manifest] {n:2d} x {old.strip()!r}")
    text, n = re.subn(r'android:authorities="(com\.facebook\.app\.FacebookContentProvider\d+)"',
                      rf'android:authorities="\1.{suffix}"', text)
    print(f"[manifest] {n:2d} x Facebook provider authority")
    open(path, "w", encoding="utf-8", newline="").write(text)

    smali = os.path.join(root, "smali", "com", "netease", "chiji", "Manifest$permission.smali")
    if os.path.exists(smali):
        s = open(smali, encoding="utf-8", newline="").read()
        s2 = s.replace(f"{OLD}.permission.C2D_MESSAGE", f"{new}.permission.C2D_MESSAGE")
        open(smali, "w", encoding="utf-8", newline="").write(s2)
        print(f"[smali]    {s.count(OLD + '.permission.C2D_MESSAGE')} x C2D_MESSAGE permission string")

    strings = os.path.join(root, "res", "values", "strings.xml")
    s = open(strings, encoding="utf-8", newline="").read()
    s2, n = re.subn(r'<string name="app_name">[^<]*</string>', f'<string name="app_name">{label}</string>', s)
    open(strings, "w", encoding="utf-8", newline="").write(s2)
    print(f"[label]    {n} x app_name -> {label!r}")
    print(f"[=] package {new}")


if __name__ == "__main__":
    main()

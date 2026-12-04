import os
import re

temp = os.environ["TEMP"]


def rows(name):
    text = open(os.path.join(temp, name), encoding="utf-8").read().splitlines()
    methods = []
    sizes = []
    mode = None
    for line in text:
        if line.startswith("== Athlete client methods"):
            mode = "m"
            continue
        if line.startswith("== Per stage"):
            mode = None
            continue
        if line.startswith("== Bundles"):
            mode = "b"
            continue
        if line.startswith("== Supply"):
            mode = "s"
            continue
        if line.startswith("== Warm"):
            mode = "w"
            continue
        if line.startswith("== ") or line.startswith("Not built"):
            mode = None
        if mode == "m" and re.match(r"\s*\d+", line):
            parts = re.split(r"\s{2,}", line.strip())
            methods.append(tuple(parts[:3]))
        if mode in ("b", "s", "w"):
            stripped = line.strip()
            if not stripped or stripped.startswith("Athlete methods") or stripped.startswith("createBasePlayer carries"):
                continue
            sizes.append(re.sub(r"\d+\.\d+", "TIME", stripped))
    return methods, sizes


before_m, before_s = rows("ros_trace_before.txt")
after_m, after_s = rows("ros_trace_after.txt")
print("methods", len(before_m), len(after_m), before_m == after_m)
if before_m != after_m:
    for index, pair in enumerate(zip(before_m, after_m)):
        if pair[0] != pair[1]:
            print("method diff", index)
            print(" before", pair[0])
            print(" after ", pair[1])
            break
    print("extra before", before_m[len(after_m) : len(after_m) + 5])
    print("extra after", after_m[len(before_m) : len(before_m) + 5])
print("sizes", len(before_s), len(after_s), before_s == after_s)
if before_s != after_s:
    for left, right in zip(before_s, after_s):
        if left != right:
            print(" size before", left)
            print(" size after ", right)
    print("extra before", before_s[len(after_s) :])
    print("extra after", after_s[len(before_s) :])

#!/usr/bin/env python3
"""Summarize in-game blockers from a phone adb logcat dump (or note10-game.log).

Usage:
  python bigworld_gateway/tools/debug_phone_logcat.py path/to/logcat.txt
  adb logcat -d -v time | python bigworld_gateway/tools/debug_phone_logcat.py -

Patterns: SDK HTTPS timeouts, stale vokdev IPs, NeoX/script DNS, patch/update success.
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict

STALE_IP = re.compile(r"45\.119\.135\.\d+")
TIMEOUT = re.compile(
    r"failed to connect to (?P<host>\S+)/(?P<ip>[\d.]+) \(port (?P<port>\d+)\)"
)
SCRIPT_DNS = re.compile(r"dns_resolve error host=(?P<host>\S+)")
SCRIPT_HTTP = re.compile(r"http_get url=(?P<url>\S+)")
PATCH_OK = re.compile(r"process_result host=.*success=True")
PROC_DIED = re.compile(r"Process com\.netease\.chiji.*has died")
FATAL = re.compile(r"Fatal signal")


def analyze(lines: list[str]) -> dict:
    hosts_timeout: Counter[str] = Counter()
    ips_timeout: Counter[str] = Counter()
    ports_timeout: Counter[str] = Counter()
    dns_fail: Counter[str] = Counter()
    script_http: list[str] = []
    flags = {
        "patch_ok": False,
        "stale_ip_hits": 0,
        "public_ip_hits": 0,
        "proc_died": 0,
        "fatal": 0,
    }

    for line in lines:
        if STALE_IP.search(line):
            flags["stale_ip_hits"] += 1
        if "36.37.169.254" in line and "failed to connect" in line:
            flags["public_ip_hits"] += 1
        m = TIMEOUT.search(line)
        if m:
            hosts_timeout[m.group("host")] += 1
            ips_timeout[m.group("ip")] += 1
            ports_timeout[m.group("port")] += 1
        m = SCRIPT_DNS.search(line)
        if m:
            dns_fail[m.group("host")] += 1
        m = SCRIPT_HTTP.search(line)
        if m:
            script_http.append(m.group("url"))
        if PATCH_OK.search(line):
            flags["patch_ok"] = True
        if PROC_DIED.search(line):
            flags["proc_died"] += 1
        if FATAL.search(line):
            flags["fatal"] += 1

    return {
        "hosts_timeout": hosts_timeout,
        "ips_timeout": ips_timeout,
        "ports_timeout": ports_timeout,
        "dns_fail": dns_fail,
        "script_http": script_http[:20],
        "flags": flags,
        "line_count": len(lines),
    }


def render(data: dict) -> str:
    f = data["flags"]
    out: list[str] = [
        "# In-game debug summary (phone logcat)",
        "",
        f"Lines: {data['line_count']}",
        f"Patch check succeeded (NeoX): **{'yes' if f['patch_ok'] else 'no'}**",
        f"Process crashes: {f['proc_died']} | Fatal signals: {f['fatal']}",
        "",
    ]

    if f["stale_ip_hits"]:
        out.append(
            f"## Stale DNS (45.119.135.*) — **{f['stale_ip_hits']}** timeout lines"
        )
        out.append(
            "Fix: Cloudflare grey A records → `36.37.169.254` "
            "(import `deploy/ownserver/vokdev-game-dns.bind`)."
        )
        out.append("")

    if f["public_ip_hits"]:
        out.append(
            f"## Public IP reachable but port closed — **{f['public_ip_hits']}** lines"
        )
        out.append(
            "DNS is correct; router→Mac→UTM must forward **TCP 443, 80, 8080, 25000** "
            "and **UDP 25000** (`OWN_SERVER.md`)."
        )
        out.append("")

    if data["hosts_timeout"]:
        out.append("## Top connection timeouts (client → host / IP)")
        for host, n in data["hosts_timeout"].most_common(12):
            out.append(f"- `{host}` × {n}")
        out.append("")
        out.append("IPs seen:")
        for ip, n in data["ips_timeout"].most_common(6):
            out.append(f"- `{ip}` × {n}")
        out.append("")

    if data["dns_fail"]:
        out.append("## In-game DNS failures (NeoX script)")
        for host, n in data["dns_fail"].most_common(10):
            out.append(f"- `{host}` × {n}")
        if any("gph.easebar.com" in h for h in data["dns_fail"]):
            out.append("")
            out.append(
                "Note: `*.gph.easebar.com` is still the original hostname in this APK. "
                "On LAN our DNS stub rewrites easebar.com; on mobile data use Wi‑Fi with "
                "our DNS, Tailscale, or a build that rewrites every SDK host."
            )
        out.append("")

    if data["script_http"]:
        out.append("## First patch/update HTTP targets")
        for url in data["script_http"][:8]:
            out.append(f"- `{url}`")
        out.append("")

    if not data["hosts_timeout"] and f["patch_ok"]:
        out.append("No SDK timeout noise in this capture; check gateway `server.log` for login/Mercury.")
    elif not f["patch_ok"] and data["hosts_timeout"]:
        out.append("## Likely symptom")
        out.append("Client stuck before or during UniSDK boot — not reaching Private-Server login.")

    return "\n".join(out) + "\n"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    src = sys.argv[1]
    if src == "-":
        lines = sys.stdin.read().splitlines()
    else:
        lines = open(src, encoding="utf-8", errors="replace").read().splitlines()
    text = render(analyze(lines))
    sys.stdout.write(text)
    if src != "-" and not src.endswith("/"):
        out = src.rsplit(".", 1)[0] + ".DEBUG.md"
        if out != src:
            open(out, "w", encoding="utf-8").write(text)
            print(f"(wrote {out})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""Minimal DNS server: answers NetEase/RoS domains with the local PC IP, forwards everything else.

Run on the PC; the emulator's UDP/53 traffic is DNAT'ed here by iptables (see setup_emulator.ps1).
"""
import socket
import struct
import threading
import time

import os

LISTEN = ("0.0.0.0", 53)
LOCAL_IP = os.environ.get("ROS_PC_IP", "192.168.1.18").strip()
UPSTREAM = ("8.8.8.8", 53)
REDIRECT_SUFFIXES = (
    "easebar.com", "netease.com", "163.com", "126.net", "netease.im",
    "rulesofsurvivalgame.com", "nease.net",
    # patched APK (decompile/tools/patch_hosts.py) points SDK hosts at our own TLD
    "easebar.lan", "netease.lan", "rulesofsurvivalgame.lan",
    # public build hosts (*.vokdev.com); LAN/Gnirehtet testing resolves them to this PC
    "vokdev.com",
)


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def parse_qname(data, off):
    labels = []
    while True:
        n = data[off]
        off += 1
        if n == 0:
            break
        labels.append(data[off:off + n].decode("ascii", "replace"))
        off += n
    return ".".join(labels).lower(), off


def build_reply(query, qend, qtype, ip):
    tid = query[:2]
    flags = b"\x81\x80"  # standard response, RD+RA, NOERROR
    question = query[12:qend + 4]
    if qtype == 1:  # A
        answer = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 30, 4) + socket.inet_aton(ip)
        counts = struct.pack(">HHHH", 1, 1, 0, 0)
    else:  # AAAA / anything else -> empty NOERROR so the client falls back to IPv4
        answer = b""
        counts = struct.pack(">HHHH", 1, 0, 0, 0)
    return tid + flags + counts + question + answer


def forward(sock, data, addr):
    try:
        up = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        up.settimeout(3)
        up.sendto(data, UPSTREAM)
        resp, _ = up.recvfrom(4096)
        sock.sendto(resp, addr)
    except Exception as e:
        log(f"[DNS] upstream error: {e}")
    finally:
        up.close()


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(LISTEN)
    except OSError:
        # Windows Internet Connection Sharing (SharedAccess) holds 0.0.0.0:53 and restarts itself
        # when stopped. A socket bound to the LAN address with SO_REUSEADDR still receives the
        # queries that are sent to that address (the phone's DNS is the PC LAN IP).
        sock.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((LOCAL_IP, LISTEN[1]))
        log(f"[DNS] 0.0.0.0:53 is busy; bound {LOCAL_IP}:{LISTEN[1]} instead")
    log(f"[*] DNS server on {LISTEN[0]}:{LISTEN[1]} -> redirecting {REDIRECT_SUFFIXES} to {LOCAL_IP}")
    while True:
        try:
            data, addr = sock.recvfrom(4096)
        except Exception:
            continue
        try:
            name, off = parse_qname(data, 12)
            qtype = struct.unpack(">H", data[off:off + 2])[0]
        except Exception:
            continue
        if any(name == s or name.endswith("." + s) for s in REDIRECT_SUFFIXES):
            log(f"[DNS] from {addr[0]}:{addr[1]} {name} (type {qtype}) -> {LOCAL_IP if qtype == 1 else 'empty'}")
            sock.sendto(build_reply(data, off, qtype, LOCAL_IP), addr)
        else:
            threading.Thread(target=forward, args=(sock, data, addr), daemon=True).start()


if __name__ == "__main__":
    main()

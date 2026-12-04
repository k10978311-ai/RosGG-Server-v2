"""Declared listen ports and start order. This module does not open sockets.

TCP and UDP share 20001 and 25000. One task binds both so the ports are not
taken twice.
"""

START_ORDER = ("http", "https", "stub-8080", "registry", "tcp", "udp")


def describe_ports() -> dict:
    return {
        "dns": 53,
        "tcp_gate": 20001,
        "udp_gate": 20001,
        "tcp_battle": 25000,
        "udp_battle": 25000,
        "http": 80,
        "https": 443,
        "sdk_stub": 8080,
    }

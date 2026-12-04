"""Outbound and inbound counts. Order is the order enqueue and dispatch already used."""

from __future__ import annotations


class PacketTracker:
    def __init__(self):
        self.out_count = 0
        self.out_bytes = 0
        self.in_count = 0
        self.in_ids = []

    def note_out(self, body: bytes):
        self.out_count += 1
        self.out_bytes += len(body or b"")

    def note_in(self, msgid: int, nbytes: int):
        self.in_count += 1
        if len(self.in_ids) < 64:
            self.in_ids.append((int(msgid), int(nbytes)))

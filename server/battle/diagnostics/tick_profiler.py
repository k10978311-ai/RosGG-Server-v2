"""Wall time for a callback. The callback's result is returned unchanged."""

from __future__ import annotations

import time


class TickProfiler:
    def __init__(self):
        self.samples = []

    def measure(self, name, fn, *args, **kwargs):
        t0 = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            dt = time.perf_counter() - t0
            self.samples.append((str(name)[:40], dt))
            if len(self.samples) > 400:
                del self.samples[:200]

    def summary(self):
        if not self.samples:
            return {"n": 0}
        vals = sorted(s[1] for s in self.samples)
        n = len(vals)
        return {
            "n": n,
            "mean_ms": round(sum(vals) / n * 1000.0, 3),
            "p95_ms": round(vals[min(n - 1, int(n * 0.95))] * 1000.0, 3),
            "max_ms": round(vals[-1] * 1000.0, 3),
        }

import time
import unittest

import tests  # noqa: F401


class SoloEngineSmokeTests(unittest.TestCase):
    def test_nine_bots_step_inside_tick_budget(self):
        """solo_engine is not the Android wire match. This only times that simulator."""
        from solo_engine.config import SoloMatchConfig
        from solo_engine.engine import SoloEngine

        engine = SoloEngine()
        match = engine.create_match([("qa-human", "QA")], SoloMatchConfig(bot_count=9, seed=1))
        self.assertTrue(engine.mark_loaded("qa-human")[0])
        samples = []
        for _ in range(20):
            started = time.perf_counter()
            engine.step(1.0 / 20.0)
            samples.append((time.perf_counter() - started) * 1000)
        samples.sort()
        p95 = samples[max(0, int(len(samples) * 0.95) - 1)]
        print(
            "solo_engine bots=%d phase=%s p95_ms=%.3f max_ms=%.3f"
            % (match.config.bot_count, match.phase, p95, samples[-1])
        )
        self.assertLess(p95, 50.0, "P95 tick %.3f ms exceeds the 20 Hz budget" % p95)


if __name__ == "__main__":
    unittest.main()

import unittest

import tests  # noqa: F401


class SupplyTests(unittest.TestCase):
    def test_unknown_box_is_refused(self):
        from modules.supply.supply_service import free_draw, paid_draw

        self.assertIsNone(free_draw(0))
        price, prizes, _rid, replayed = paid_draw(0, 1, False, request_id="qa-missing-box")
        self.assertEqual(price, 0)
        self.assertEqual(prizes, [])
        self.assertFalse(replayed)

    def test_paid_draw_replays_the_same_prizes(self):
        from modules.supply import lucky_draw, supply_catalog
        from modules.supply.supply_service import paid_draw

        sid = next(
            box for box in supply_catalog.supplement_info()
            if lucky_draw.box_on_sale(box) and lucky_draw.draw(box, 1)
        )
        currency = supply_catalog.box_currencies(sid)[0]
        price, prizes, rid, replayed = paid_draw(sid, currency, False, request_id="qa-replay-draw")
        self.assertFalse(replayed)
        self.assertTrue(prizes)
        again = paid_draw(sid, currency, False, request_id=rid)
        self.assertEqual(again[0], price)
        self.assertEqual(again[1], prizes)
        self.assertTrue(again[3])

    def test_catalog_blob_is_stable_and_under_100ms(self):
        import time

        from modules.supply.supply_service import catalog_blob

        first = time.perf_counter()
        cold = catalog_blob()
        cold_ms = (time.perf_counter() - first) * 1000
        second = time.perf_counter()
        warm = catalog_blob()
        warm_ms = (time.perf_counter() - second) * 1000
        self.assertEqual(cold, warm)
        self.assertGreater(len(warm), 1000)
        self.assertLess(warm_ms, 100.0, "warm Supply catalogue took %.3f ms" % warm_ms)
        print("supply catalog cold_ms=%.3f warm_ms=%.3f bytes=%d" % (cold_ms, warm_ms, len(warm)))


if __name__ == "__main__":
    unittest.main()

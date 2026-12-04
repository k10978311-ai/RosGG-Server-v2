import os
import unittest

import tests  # noqa: F401


class ChristmasSeason(unittest.TestCase):
    def test_catalog_covers_every_cosmetic(self):
        from modules.events.christmas import COSMETICS, catalog_ids

        self.assertEqual(catalog_ids(), set(COSMETICS))

    def test_first_apply_equips_the_lobby_and_grants_missing_clothes(self):
        from modules.events.christmas import XMAS_THEME_ID, plan

        missing, outfit, changed = plan(
            [{"prop_id": 1110459}],
            {"theme": 270002, "wear": [1110459]},
            False,
            {XMAS_THEME_ID, 1110306, 104011},
        )
        self.assertIn(1110306, missing)
        self.assertIn(104011, missing)
        self.assertNotIn(1110459, missing)
        self.assertTrue(changed)
        self.assertEqual(outfit["theme"], XMAS_THEME_ID)
        self.assertEqual(outfit["wear"], [1110459])

    def test_a_later_theme_choice_is_kept(self):
        from modules.events.christmas import XMAS_THEME_ID, plan

        missing, outfit, changed = plan(
            [{"prop_id": XMAS_THEME_ID}],
            {"theme": 270002, "wear": [1110459]},
            True,
            {XMAS_THEME_ID},
        )
        self.assertEqual(missing, [])
        self.assertFalse(changed)
        self.assertEqual(outfit["theme"], 270002)

    def test_banner_is_the_christmas_board_and_does_not_pop(self):
        from modules.events.christmas import BANNER_ID, advertisements

        ads = advertisements()
        ad = ads[BANNER_ID]
        self.assertTrue(ad[b"isBannerShow"])
        self.assertTrue(ad[b"isOtherShow"])
        self.assertFalse(ad[b"isPopShow"])
        self.assertFalse(ad[b"isCenterShow"])
        self.assertEqual(ad[b"open_way"], 9999)
        self.assertNotIn(b"openVipLevel", ad)
        self.assertTrue(ad[b"thumbnail"].endswith(b"christmas_board.png"))
        self.assertIn(b"host", ad)
        self.assertIn(b"ID", ad)

    def test_switch_off_skips_notices(self):
        from modules.events import christmas

        previous = os.environ.get("CHRISTMAS_SEASON")
        os.environ["CHRISTMAS_SEASON"] = "off"
        try:
            self.assertEqual(christmas.apply({"items": [], "outfit": {}}), [])
            self.assertEqual(christmas.notice_calls(), b"")
            self.assertEqual(christmas.advertisements(), {})
        finally:
            if previous is None:
                os.environ.pop("CHRISTMAS_SEASON", None)
            else:
                os.environ["CHRISTMAS_SEASON"] = previous

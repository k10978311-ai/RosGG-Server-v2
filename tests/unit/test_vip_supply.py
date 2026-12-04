import unittest

import tests  # noqa: F401


class VipSupplyClick(unittest.TestCase):
    def test_both_cards_include_an_empty_rebate_coupon(self):
        from modules.vip.service import GOLD, SILVER, vip_info

        info = vip_info({})
        for card in (SILVER, GOLD):
            self.assertEqual(info[card]["rebateCoupon"], {})
            self.assertIn("rewardStatus", info[card])

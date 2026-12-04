"""The HTTP store list and the Top-up grant read one pay table."""

import unittest

import tests  # noqa: F401


class StoreProductTests(unittest.TestCase):
    def test_common_usd_packs_keep_the_table_price(self):
        from modules.payments.payment_repository import grant, sdk_products

        products = {row["id"]: row for row in sdk_products()}
        small = products["com.netease.h45na.6"]
        self.assertEqual(small["price"], "0.99")
        self.assertEqual(small["currency"], "USD")
        self.assertEqual(small["goods_id"], small["id"])
        self.assertEqual(grant(small["id"]), (60, 0))
        self.assertEqual(products["com.netease.h45na.68"]["price"], "9.99")
        self.assertNotIn("com.netease.h45na.60", products)
        self.assertTrue(all(row["currency"] == "USD" for row in products.values()))
        self.assertNotIn("com.netease.h45na.6axe", products)

    def test_product_list_is_cached_with_the_table(self):
        from modules.payments import payment_repository

        first = payment_repository.sdk_products()
        second = payment_repository.sdk_products()
        self.assertIs(first, second)
        self.assertGreater(len(first), 8)

import unittest

import tests  # noqa: F401


class DecomposeRepeats(unittest.TestCase):
    def test_keeps_one_copy_and_pays_shards_for_the_rest(self):
        from modules.catalog.convert import plan_decompose

        consumes, grants = plan_decompose([120398, 120398], {120398: 10})
        self.assertEqual(consumes, [(120398, 9)])
        self.assertEqual(grants, {4: 2250})

    def test_legendary_outfits_pay_honor_chips(self):
        from modules.catalog.convert import plan_decompose

        # Dialog counts are the extra copies: x4, x2, x3, x2 at 15 honor chips each.
        consumes, grants = plan_decompose(
            [110927, 110826, 111017, 111278],
            {110927: 5, 110826: 3, 111017: 4, 111278: 3},
        )
        self.assertEqual(consumes, [(110927, 4), (110826, 2), (111017, 3), (111278, 2)])
        self.assertEqual(grants, {10: 165})

    def test_a_single_copy_is_not_converted(self):
        from modules.catalog.convert import plan_decompose

        consumes, grants = plan_decompose([1110459], {1110459: 1})
        self.assertEqual(consumes, [])
        self.assertEqual(grants, {})

import os
import unittest

import tests  # noqa: F401


class NormalPlayDefaults(unittest.TestCase):
    def test_unset_seed_is_gold_only_and_tickets_are_zero(self):
        from core.config import ros_env, seed_currency_spec, seed_ticket_count

        saved = {name: os.environ.pop(name, None) for name in
                 ("ROS_ENV", "ATHLETE_SEED_CURRENCY", "ATHLETE_SEED_TICKETS", "GATEWAY_FREE_BRAVE_BOOK_PASS")}
        try:
            self.assertEqual(ros_env(), "normal")
            self.assertEqual(seed_currency_spec(), "1:10000")
            self.assertEqual(seed_ticket_count(), 0)
            from modules.economy.wallet_service import seed_currencies
            from modules.season._training_impl import free_brave_book_pass

            self.assertEqual(seed_currencies(), [(1, 10000)])
            self.assertFalse(free_brave_book_pass())
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_explicit_seed_is_kept(self):
        from modules.economy.wallet_service import seed_currencies

        previous = os.environ.get("ATHLETE_SEED_CURRENCY")
        os.environ["ATHLETE_SEED_CURRENCY"] = "1:10000,2:1000"
        try:
            self.assertEqual(dict(seed_currencies()), {1: 10000, 2: 1000})
        finally:
            if previous is None:
                os.environ.pop("ATHLETE_SEED_CURRENCY", None)
            else:
                os.environ["ATHLETE_SEED_CURRENCY"] = previous


if __name__ == "__main__":
    unittest.main()

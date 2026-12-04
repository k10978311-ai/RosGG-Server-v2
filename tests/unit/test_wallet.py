import unittest

import tests  # noqa: F401


class WalletTests(unittest.TestCase):
    def setUp(self):
        import infrastructure.api.account_link as account_link

        self._link = account_link
        self._previous = account_link._current
        account_link._current = None

    def tearDown(self):
        self._link._current = self._previous

    def test_pay_refuses_overdraft(self):
        from modules.economy.currency import YUANBAO
        from modules.economy.wallet_service import Wallet

        wallet = Wallet({YUANBAO: 10})
        self.assertFalse(wallet.pay(YUANBAO, 11))
        self.assertEqual(wallet.balances[YUANBAO], 10)

    def test_same_request_id_does_not_charge_twice(self):
        from modules.economy.currency import YUANBAO
        from modules.economy.transaction import settle
        from modules.economy.wallet_service import Wallet

        wallet = Wallet({YUANBAO: 100})
        owned = set()
        first, _ = settle(wallet, 30, [101], "qa", owned=owned, request_id="qa-draw-1")
        second, _ = settle(wallet, 30, [101], "qa", owned=owned, request_id="qa-draw-1")
        self.assertTrue(first)
        self.assertTrue(second)
        self.assertEqual(wallet.balances[YUANBAO], 70)
        self.assertEqual(owned, {101})

    def test_draw_uses_the_session_balance_when_the_account_server_is_down(self):
        from modules.economy.currency import YUANBAO
        from modules.economy import transaction
        from modules.economy.wallet_service import Wallet

        wallet = Wallet({YUANBAO: 76570})
        owned = set()
        previous = self._link.purchase
        self._link._current = {"external_uid": "9547712472"}
        self._link.purchase = lambda *args, **kwargs: None
        transaction._PENDING_LINK.clear()
        try:
            ok, _ = transaction.settle(
                wallet, 1150, [101], "draw:9546", owned=owned, request_id="offline-draw")
        finally:
            self._link.purchase = previous
            transaction._PENDING_LINK.clear()
        self.assertTrue(ok)
        self.assertEqual(wallet.balances[YUANBAO], 75420)
        self.assertEqual(owned, {101})


if __name__ == "__main__":
    unittest.main()

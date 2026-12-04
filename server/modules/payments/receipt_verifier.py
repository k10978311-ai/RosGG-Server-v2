"""Receipt verification — production must not trust client payment-success blobs.

Private sandbox top-up never calls this; it uses ``GATEWAY_PRIVATE_TOPUP`` +
``_complete_private_pay`` only. Real store receipts remain BLOCKED until an authorized
provider is wired.
"""

from __future__ import annotations

import os


def verify_receipt(_receipt: str | bytes | None) -> bool:
    """Return True only when explicitly enabled for a future provider integration.

    Default False: an unverified client payment-success message is never proof of payment.
    """
    if os.environ.get("GATEWAY_ACCEPT_CLIENT_RECEIPTS", "").strip().lower() in ("1", "on", "true", "yes"):
        # Dev escape hatch only — never enable for production.
        return bool(_receipt)
    return False

from odoo import models

from .vn_payment_intent import BANK_TRANSFER_PROVIDERS


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    def _statement_keys(self, intent):
        """Strings that identify the intent in the label of its bank statement line."""
        if self.provider not in BANK_TRANSFER_PROVIDERS:
            return []
        if self.provider == 'payos':
            # PayOS puts `POS` + the last 6 digits of the order code in the transfer memo (see the PayOS adapter).
            return [f"POS{int(intent.provider_ref) % 10**6:06d}"]
        return [intent.provider_ref]

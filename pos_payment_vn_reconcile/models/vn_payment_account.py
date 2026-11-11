from odoo import models


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    def _statement_keys(self, intent):
        """Strings that identify the intent in the label of its bank statement line."""
        if self.provider == 'payos':
            # PayOS puts `POS` + the last 6 digits of the order code in the transfer memo (see the PayOS adapter).
            return [f"POS{int(intent.provider_ref) % 10**6:06d}"]
        return [intent.provider_ref]

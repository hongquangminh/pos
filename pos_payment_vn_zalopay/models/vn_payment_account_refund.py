import time

from odoo import _, fields, models

from .. import utils

# return_code of Refund / Query Refund Status.
RETURN_SUCCESS, RETURN_FAILED, RETURN_PROCESSING = 1, 2, 3
# sub_return_code of Query Refund Status that mean "not finished yet": -1 waiting for approval, -16 in progress,
# -101 refund id not found (the request may not be visible yet).
# shortcut: -101 is never turned into a failure, so a refund ZaloPay lost stays pending: check the Merchant Portal.
PENDING_SUB_CODES = (-1, -16, -101)


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    def _refund_supported(self):
        return self.provider == 'zalopay' or super()._refund_supported()

    def _refund_new_ref(self):
        if self.provider != 'zalopay':
            return super()._refund_new_ref()
        # `yymmdd_<app_id>_<unique>`, the format ZaloPay requires for `m_refund_id`.
        return f"{utils.vn_day(fields.Datetime.now())}_{self.zalopay_app_id}_{int(time.time() * 1000)}"

    def _refund_payment(self, refund):
        if self.provider != 'zalopay':
            return super()._refund_payment(refund)
        intent = refund.intent_id
        # ZaloPay wants its own transaction id: the callback gave it, the query API gives it again when missing.
        zp_trans_id = intent.provider_txn_id or self._query_payment(intent).get('txn_id')
        if not zp_trans_id:
            return {'state': 'failed', 'message': _("ZaloPay does not know a paid order for this QR.")}
        description = f"Hoan tien POS {refund.pos_order_ref or intent.provider_ref}"[:256]
        timestamp = int(time.time() * 1000)
        # A transport error raises: the base then keeps the refund pending, because ZaloPay may have received it.
        data = self._zalopay_request('/v2/refund', {
            'app_id': self.zalopay_app_id,
            'm_refund_id': refund.provider_ref,
            'zp_trans_id': zp_trans_id,
            'amount': refund.amount,
            'timestamp': timestamp,
            'description': description,
            'mac': utils.sign_refund(self.zalopay_app_id, zp_trans_id, refund.amount, description, timestamp,
                                     self.zalopay_key1),
        })
        if data.get('return_code') in (RETURN_SUCCESS, RETURN_PROCESSING):
            # ZaloPay only says it received the request: `_query_refund` closes it.
            return {'state': 'pending', 'txn_id': str(data.get('refund_id') or '') or None, 'payload': data}
        return {'state': 'failed', 'payload': data, 'message': _(
            "ZaloPay refused the refund: %s", data.get('sub_return_message') or data.get('return_message'))}

    def _query_refund(self, refund):
        if self.provider != 'zalopay':
            return super()._query_refund(refund)
        timestamp = int(time.time() * 1000)
        data = self._zalopay_request('/v2/query_refund', {
            'app_id': self.zalopay_app_id,
            'm_refund_id': refund.provider_ref,
            'timestamp': timestamp,
            'mac': utils.sign_query_refund(self.zalopay_app_id, refund.provider_ref, timestamp, self.zalopay_key1),
        })
        code = data.get('return_code')
        if code == RETURN_SUCCESS:
            return {'state': 'done', 'payload': data}
        if code == RETURN_PROCESSING or data.get('sub_return_code') in PENDING_SUB_CODES:
            return {'state': 'pending'}
        if code == RETURN_FAILED:
            return {'state': 'failed', 'payload': data, 'message': _(
                "ZaloPay did not complete the refund: %s",
                data.get('sub_return_message') or data.get('return_message'))}
        return {'state': 'pending', 'message': _("ZaloPay answered something unexpected.")}

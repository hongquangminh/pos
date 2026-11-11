import uuid

from odoo import _, models

from .. import utils

REFUND_PATH = '/v2/gateway/api/refund'
# resultCode of a refund that is accepted and being processed: not final.
RESULT_PROCESSING = (7000, 7002)


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    def _refund_supported(self):
        return self.provider == 'momo' or super()._refund_supported()

    def _refund_payment(self, refund):
        if self.provider != 'momo':
            return super()._refund_payment(refund)
        intent = refund.intent_id
        # MoMo wants its own transaction id: the IPN gave it, the query API gives it again when it is missing.
        trans_id = intent.provider_txn_id or self._query_payment(intent).get('txn_id')
        if not trans_id:
            return {'state': 'failed', 'message': _("MoMo does not know a paid transaction for this QR.")}
        body = {
            'partnerCode': self.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'orderId': refund.provider_ref,
            'amount': refund.amount,
            'transId': int(trans_id),
            'lang': 'vi',
            'description': f"Hoan tien POS {refund.pos_order_ref or intent.provider_ref}",
        }
        body['signature'] = utils.sign_refund(body, self.momo_access_key, self.momo_secret_key)
        # A transport error raises: the base then keeps the refund pending, because MoMo may have processed it.
        data = self._momo_request(REFUND_PATH, body)
        code = data.get('resultCode')
        result = {'txn_id': str(data['transId']) if data.get('transId') else None, 'payload': data}
        if code == 0:
            return {**result, 'state': 'done'}
        if code in RESULT_PROCESSING:
            # shortcut: no poll of the refund query API, so it stays pending until someone checks the MoMo portal.
            return {**result, 'state': 'pending', 'message': data.get('message')}
        return {**result, 'state': 'failed', 'message': _("MoMo refused the refund: %(message)s (code %(code)s)",
                                                           message=data.get('message'), code=code)}

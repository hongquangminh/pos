import uuid

from odoo import _, fields, models
from odoo.http import request

from .. import utils

API_VERSION = '2.1.0'
# vnp_TransactionType of a `refund` request: 02 refunds the whole payment, 03 a part of it.
REFUND_FULL, REFUND_PARTIAL = '02', '03'
# vnp_TransactionStatus 09 of a `refund` answer: VNPay rejected the refund (05/06: being processed or sent to the bank).
REFUND_REJECTED_STATUS = '09'


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    def _refund_supported(self):
        return self.provider == 'vnpay' or super()._refund_supported()

    def _refund_payment(self, refund):
        if self.provider != 'vnpay':
            return super()._refund_payment(refund)
        intent = refund.intent_id
        body = {
            'vnp_RequestId': uuid.uuid4().hex,
            'vnp_Version': API_VERSION,
            'vnp_Command': 'refund',
            'vnp_TmnCode': self.vnpay_tmn_code,
            'vnp_TransactionType': REFUND_FULL if refund.amount == intent.paid_amount else REFUND_PARTIAL,
            'vnp_TxnRef': intent.provider_ref,
            'vnp_Amount': refund.amount * 100,
            'vnp_OrderInfo': utils.order_info(f"Hoan tien POS {refund.pos_order_ref or intent.provider_ref}"),
            'vnp_TransactionNo': intent.provider_txn_id or '0',
            # The same date the payment was created with (and `querydr` replays).
            'vnp_TransactionDate': utils.vn_date(intent.create_date),
            'vnp_CreateBy': utils.order_info(refund.create_uid.name) or 'odoo',
            'vnp_CreateDate': utils.vn_date(fields.Datetime.now()),
            'vnp_IpAddr': request.httprequest.remote_addr if request else '127.0.0.1',
        }
        body['vnp_SecureHash'] = utils.sign_refund_request(
            body['vnp_RequestId'], body['vnp_Version'], self.vnpay_tmn_code, body['vnp_TransactionType'],
            body['vnp_TxnRef'], body['vnp_Amount'], body['vnp_TransactionNo'], body['vnp_TransactionDate'],
            body['vnp_CreateBy'], body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'],
            self.vnpay_hash_secret)
        # A transport error raises: the base then keeps the refund pending, because VNPay may have processed it.
        data = self._vnpay_request(body)
        if data.get('vnp_ResponseCode') != '00':
            return {'state': 'failed', 'payload': data, 'message': _(
                "VNPay refused the refund: %(message)s (code %(code)s)",
                message=data.get('vnp_Message'), code=data.get('vnp_ResponseCode'))}
        result = {'txn_id': data.get('vnp_TransactionNo'), 'payload': data}
        if not utils.verify_refund_response(data, self.vnpay_tmn_code, self.vnpay_hash_secret):
            # The answer says "done" but cannot be trusted: the money may have left. Not failed, not done.
            return {**result, 'state': 'pending', 'message': _(
                "VNPay accepted the refund but its answer has an invalid signature: check it in the VNPay portal.")}
        if data.get('vnp_TransactionStatus') == REFUND_REJECTED_STATUS:
            return {**result, 'state': 'failed', 'message': _("VNPay rejected the refund (status 09).")}
        return {**result, 'state': 'done'}

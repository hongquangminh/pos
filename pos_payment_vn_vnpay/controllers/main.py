import hmac
import logging

from odoo import http
from odoo.http import request

from .. import utils

_logger = logging.getLogger(__name__)

IPN_OK = {'RspCode': '00', 'Message': 'Confirm Success'}
IPN_NOT_FOUND = {'RspCode': '01', 'Message': 'Order not found'}
IPN_ALREADY_CONFIRMED = {'RspCode': '02', 'Message': 'Order already confirmed'}
IPN_INVALID_CHECKSUM = {'RspCode': '97', 'Message': 'Invalid signature'}

PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title></head>
<body style="font-family:sans-serif;text-align:center;padding:3rem 1rem"><h2>{title}</h2><p>{text}</p></body></html>"""


class VnpayPosController(http.Controller):

    def _page(self, title, text, status=200):
        return request.make_response(
            PAGE.format(title=title, text=text), status=status, headers=[('Content-Type', 'text/html; charset=utf-8')])

    def _find_intent(self, data):
        """The intent of a signed VNPay message, or None. The signature is checked with the secret of the
        account that created the payment: nothing else can authenticate the call."""
        txn_ref = data.get('vnp_TxnRef')
        if not txn_ref:
            return None, None
        intents = request.env['vn.payment.intent'].sudo().search([
            ('provider_ref', '=', txn_ref), ('account_id.provider', '=', 'vnpay')])
        if not intents:
            return None, None
        for intent in intents:
            account = intent.account_id
            if utils.verify(data, account.vnpay_hash_secret) and data.get('vnp_TmnCode') == account.vnpay_tmn_code:
                return intent, True
        return intents[0], False

    def _apply(self, intent, data):
        """Record a signed VNPay result. Returns the IPN answer."""
        if data.get('vnp_ResponseCode') == '00' and data.get('vnp_TransactionStatus') in (None, '00'):
            txn_id = data.get('vnp_TransactionNo')
            amount = int(data.get('vnp_Amount', '0')) // 100 if data.get('vnp_Amount', '').isdigit() else 0
            if intent.state == 'paid' and intent.provider_txn_id == txn_id:
                return IPN_ALREADY_CONFIRMED
            intent._mark_paid(txn_id, amount, dict(data))
        elif data.get('vnp_ResponseCode') in ('24', '11') or data.get('vnp_TransactionStatus') == '02':
            # Cancelled, window elapsed or refused by the bank: the cashier gets a new QR.
            intent._close('cancelled')
        # Anything else (e.g. 07, flagged by VNPay) stays pending: the cron and the cashier's check ask VNPay.
        return IPN_OK

    @http.route('/vn_pay/vnpay/ipn', type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def vnpay_ipn(self, **data):
        """VNPay -> Odoo. The answer tells VNPay whether to retry (anything but 00 does)."""
        intent, verified = self._find_intent(data)
        if not intent:
            return request.make_json_response(IPN_NOT_FOUND)
        if not verified:
            _logger.warning("VNPay IPN with a bad signature for %s", data.get('vnp_TxnRef'))
            return request.make_json_response(IPN_INVALID_CHECKSUM)
        return request.make_json_response(self._apply(intent, data))

    @http.route('/vn_pay/vnpay/return', type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def vnpay_return(self, **data):
        """The customer's phone is back from VNPay. The signed result is applied like an IPN (it also covers an
        IPN URL VNPay was not given); the page only tells the customer to hand back to the cashier."""
        intent, verified = self._find_intent(data)
        if intent and verified:
            self._apply(intent, data)
            paid = data.get('vnp_ResponseCode') == '00'
            if paid:
                return self._page("Thanh toán thành công / Payment received",
                                  "Cảm ơn quý khách. Bạn có thể đóng trang này. / Thank you, you can close this page.")
        return self._page("Thanh toán chưa hoàn tất / Payment not completed",
                          "Vui lòng liên hệ thu ngân. / Please ask the cashier.")

    @http.route('/vn_pay/vnpay/pay/<int:intent_id>/<string:token>', type='http', auth='public', methods=['GET'],
                save_session=False)
    def vnpay_pay(self, intent_id, token):
        """What the QR opens on the customer's phone: forwards to the VNPay page while the payment is
        open, and to nothing once the cashier cancelled it (VNPay cannot revoke a link)."""
        intent = request.env['vn.payment.intent'].sudo().browse(intent_id).exists()
        account = intent.account_id
        if (not intent or account.provider != 'vnpay'
                or not hmac.compare_digest(account._vnpay_pay_token(intent), token)):
            return self._page("Không tìm thấy / Not found", "", status=404)
        if intent.state != 'pending' or not intent.checkout_url:
            return self._page(
                "Mã QR đã hết hiệu lực / This QR is no longer valid",
                "Vui lòng yêu cầu thu ngân tạo mã mới. / Please ask the cashier for a new code.", status=410)
        return request.redirect(intent.checkout_url, local=False)

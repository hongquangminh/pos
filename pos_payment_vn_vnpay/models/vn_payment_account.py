import time
from datetime import timedelta
from urllib.parse import urlsplit

from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError, ValidationError
from odoo.http import request

from .. import utils

SANDBOX_PAYMENT_URL = 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
SANDBOX_API_URL = 'https://sandbox.vnpayment.vn/merchant_webapi/api/transaction'
# shortcut: production hosts as in VNPay's integration kit; each store can override them on the account.
PRODUCTION_PAYMENT_URL = 'https://pay.vnpay.vn/vpcpay.html'
PRODUCTION_API_URL = 'https://pay.vnpay.vn/merchant_webapi/api/transaction'
API_VERSION = '2.1.0'
TIMEOUT = 10
# shortcut: fixed link lifetime, make it a field on the account if stores need different values.
LINK_LIFETIME = timedelta(minutes=15)

# vnp_ResponseCode / vnp_TransactionStatus of a payment that did not happen and cannot be retried on this link.
FAILED_STATUS = '02'


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('vnpay', 'VNPay')], ondelete={'vnpay': 'cascade'})
    vnpay_tmn_code = fields.Char(string="Terminal Code (TmnCode)", groups='base.group_system')
    vnpay_hash_secret = fields.Char(string="Hash Secret", groups='base.group_system')
    vnpay_sandbox = fields.Boolean(string="VNPay Sandbox", default=True, groups='base.group_system')
    vnpay_payment_url = fields.Char(string="Payment URL", groups='base.group_system')
    vnpay_api_url = fields.Char(string="VNPay API URL", groups='base.group_system')

    def _compute_webhook_url(self):
        super()._compute_webhook_url()
        base = self._vn_base_url()
        for account in self.filtered(lambda a: a.provider == 'vnpay'):
            # VNPay keeps one IPN URL per terminal: it cannot carry the account id.
            account.webhook_url = f"{base}/vn_pay/vnpay/ipn"

    # ---- helpers --------------------------------------------------------------

    def _vnpay_payment_url(self):
        self.ensure_one()
        return self.vnpay_payment_url or (SANDBOX_PAYMENT_URL if self.vnpay_sandbox else PRODUCTION_PAYMENT_URL)

    def _vnpay_api_url(self):
        self.ensure_one()
        return self.vnpay_api_url or (SANDBOX_API_URL if self.vnpay_sandbox else PRODUCTION_API_URL)

    @api.model
    def _vnpay_pay_token(self, intent):
        """The QR carries a short link of ours, not the long signed VNPay URL: a smaller, easier QR to scan."""
        return tools.hmac(self.env(su=True), 'vn_pay_vnpay', intent.id)[:32]

    def _vnpay_request(self, body):
        self.ensure_one()
        return self._vn_http_json('VNPay', 'POST', self._vnpay_api_url(), timeout=TIMEOUT, json=body)

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'vnpay':
            return super()._create_payment(intent)
        txn_ref = self._vn_new_reference()
        base_url = self._vn_base_url()
        created = intent.create_date
        params = {
            'vnp_Version': API_VERSION,
            'vnp_Command': 'pay',
            'vnp_TmnCode': self.vnpay_tmn_code,
            'vnp_Amount': intent.amount * 100,
            'vnp_CurrCode': 'VND',
            'vnp_TxnRef': txn_ref,
            'vnp_OrderInfo': utils.order_info(f"Thanh toan POS {intent.pos_order_ref or txn_ref}"),
            'vnp_OrderType': 'other',
            'vnp_Locale': 'vn',
            'vnp_ReturnUrl': f"{base_url}/vn_pay/vnpay/return",
            'vnp_IpAddr': request.httprequest.remote_addr if request else '127.0.0.1',
            # The same date is replayed to ask VNPay about the payment (querydr).
            'vnp_CreateDate': utils.vn_date(created),
            'vnp_ExpireDate': utils.vn_date(created + LINK_LIFETIME),
        }
        params['vnp_SecureHash'] = utils.sign(params, self.vnpay_hash_secret)
        query = f"{utils.to_query(params)}&vnp_SecureHash={params['vnp_SecureHash']}"
        intent.write({
            'provider_ref': txn_ref,
            'checkout_url': f"{self._vnpay_payment_url()}?{query}",
            'qr_code': f"{base_url}/vn_pay/vnpay/pay/{intent.id}/{self._vnpay_pay_token(intent)}",
        })

    def _cancel_payment(self, intent):
        """VNPay cannot revoke a payment link. Cancelling closes the intent: our short link in the QR then
        stops forwarding to VNPay, and the link expires by itself."""
        if self.provider != 'vnpay':
            return super()._cancel_payment(intent)

    def _vnpay_query(self, txn_ref, created):
        """Ask VNPay about the payment `txn_ref` started at `created` (querydr)."""
        body = {
            'vnp_RequestId': f"{int(time.time() * 1000)}{self.id}",
            'vnp_Version': API_VERSION,
            'vnp_Command': 'querydr',
            'vnp_TmnCode': self.vnpay_tmn_code,
            'vnp_TxnRef': txn_ref,
            'vnp_OrderInfo': utils.order_info(f"Query {txn_ref}"),
            'vnp_TransactionDate': utils.vn_date(created),
            'vnp_CreateDate': utils.vn_date(fields.Datetime.now()),
            'vnp_IpAddr': '127.0.0.1',
        }
        body['vnp_SecureHash'] = utils.sign_query_request(
            body['vnp_RequestId'], body['vnp_Version'], self.vnpay_tmn_code, body['vnp_TxnRef'],
            body['vnp_TransactionDate'], body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'],
            self.vnpay_hash_secret)
        return self._vnpay_request(body)

    def _query_payment(self, intent):
        if self.provider != 'vnpay':
            return super()._query_payment(intent)
        data = self._vnpay_query(intent.provider_ref, intent.create_date)
        if data.get('vnp_ResponseCode') != '00':
            # E.g. 91: the customer never reached the VNPay page. Believed without a signature: it only
            # means "nothing to record yet".
            return {'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False}
        if not utils.verify_query_response(data, self.vnpay_tmn_code, self.vnpay_hash_secret):
            raise UserError(_("VNPay answered with an invalid signature."))
        status = data.get('vnp_TransactionStatus')
        return {
            'paid': status == '00',
            'amount': int(data.get('vnp_Amount') or 0) // 100 if status == '00' else 0,
            'txn_id': data.get('vnp_TransactionNo'),
            'cancelled': status == FAILED_STATUS,
        }

    def _vn_check_credentials(self):
        if self.provider != 'vnpay':
            return super()._vn_check_credentials()
        # An unknown payment (91) means VNPay accepted the terminal code and the signature; 02 and 97 are the
        # terminal code and the hash secret refused.
        data = self._vnpay_query(f"CHECK{int(time.time() * 1000)}", fields.Datetime.now())
        if data.get('vnp_ResponseCode') in ('00', '91'):
            return [('ok', _("VNPay accepted the Terminal Code and the Hash Secret."))]
        return [('fail', _("VNPay refused the check: %s (code %s). Check the Terminal Code, the Hash Secret and the "
                           "Sandbox switch (a sandbox terminal does not work on the production URL).",
                           data.get('vnp_Message'), data.get('vnp_ResponseCode')))]

    @api.constrains('vnpay_payment_url', 'vnpay_api_url')
    def _check_vnpay_urls_are_https(self):
        """A custom gateway URL must be HTTPS: some answers of the gateway carry no signature, TLS is what
        authenticates them, and the payment page gets the customer's card or wallet."""
        for record in self.sudo():
            for name in ('vnpay_payment_url', 'vnpay_api_url'):
                url = record[name]
                if url and (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname):
                    raise ValidationError(_("%(field)s must be an https:// address.",
                                            field=record._fields[name].string))

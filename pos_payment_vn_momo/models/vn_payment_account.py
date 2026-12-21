import uuid
from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import utils

SANDBOX_URL = 'https://test-payment.momo.vn'
PRODUCTION_URL = 'https://payment.momo.vn'
TIMEOUT = 30  # MoMo asks for at least 30 s on every call.

RESULT_PAID = 0  # resultCode of a payment that went through
RESULT_ORDER_UNKNOWN = 42
# did not happen and cannot be retried on this link: 1003 cancelled, 1005 expired, 1006 refused by the customer,
# 1002 rejected by the card issuer, 1007 account missing or inactive (both seen on the sandbox and a live account)
RESULT_CANCELLED = (1002, 1003, 1005, 1006, 1007)


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('momo', 'MoMo')], ondelete={'momo': 'cascade'})
    momo_partner_code = fields.Char(string="Partner Code", groups='base.group_system')
    momo_access_key = fields.Char(string="Access Key", groups='base.group_system')
    momo_secret_key = fields.Char(string="Secret Key", groups='base.group_system')
    momo_request_type = fields.Selection(
        string="Payment Type",
        selection=[
            ('captureWallet', "MoMo wallet (QR of the MoMo app)"),
            ('payWithATM', "Domestic ATM card (QR of a web page)"),
            ('payWithCC', "Credit card (QR of a web page)"),
        ],
        default='captureWallet', required=True, groups='base.group_system',
        help="The `requestType` of the create request. The MoMo wallet is the tested one: "
             "its QR is read by the MoMo app. "
             "The card types show the QR of the MoMo web payment page, which any phone camera opens; they need to be "
             "enabled by MoMo for your partner code and are meant for tests without the MoMo test app.")
    momo_sandbox = fields.Boolean(string="MoMo Sandbox", default=True, groups='base.group_system')
    momo_api_url = fields.Char(string="MoMo API URL", groups='base.group_system')

    def _compute_webhook_url(self):
        super()._compute_webhook_url()
        base = self._vn_base_url()
        for account in self.filtered(lambda a: a.provider == 'momo'):
            # MoMo takes the IPN URL in every payment request, so each account has its own.
            account.webhook_url = f"{base}/vn_pay/momo/{account.id}/ipn" if account.id else False

    # ---- helpers --------------------------------------------------------------

    def _momo_api_url(self):
        self.ensure_one()
        return self.momo_api_url or (SANDBOX_URL if self.momo_sandbox else PRODUCTION_URL)

    def _momo_request(self, path, body):
        self.ensure_one()
        return self._vn_http_json('MoMo', 'POST', self._momo_api_url() + path, timeout=TIMEOUT, json=body)

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'momo':
            return super()._create_payment(intent)
        order_id = self._vn_new_reference()
        base_url = self._vn_base_url()
        body = {
            'partnerCode': self.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'amount': str(intent.amount),
            'orderId': order_id,
            'orderInfo': f"Thanh toan POS {intent.pos_order_ref or order_id}",
            'redirectUrl': f"{base_url}/vn_pay/momo/{self.id}/return",
            'ipnUrl': f"{base_url}/vn_pay/momo/{self.id}/ipn",
            'requestType': self.momo_request_type,
            'extraData': '',
            'lang': 'vi',
        }
        body['signature'] = utils.sign_create(body, self.momo_access_key, self.momo_secret_key)
        data = self._momo_request('/v2/gateway/api/create', body)
        if data.get('resultCode') != RESULT_PAID or not (data.get('qrCodeUrl') or data.get('payUrl')):
            raise UserError(_("MoMo refused the payment: %s (code %s)", data.get('message'), data.get('resultCode')))
        # The QR of the MoMo app scanner; the web payment page is the fallback, and the answer for card types.
        wallet_qr = data.get('qrCodeUrl') if self.momo_request_type == 'captureWallet' else None
        intent.write({
            'provider_ref': order_id,
            'checkout_url': data.get('payUrl'),
            'qr_code': wallet_qr or data.get('payUrl'),
        })

    def _cancel_payment(self, intent):
        """MoMo has no call to revoke a payment request: it expires by itself, and a payment that still
        arrives after the cashier cancelled is kept visible by the intent as a mismatch."""
        if self.provider != 'momo':
            return super()._cancel_payment(intent)

    def _momo_query(self, order_id):
        body = {
            'partnerCode': self.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'orderId': order_id,
            'lang': 'vi',
        }
        body['signature'] = utils.sign_query(body, self.momo_access_key, self.momo_secret_key)
        return self._momo_request('/v2/gateway/api/query', body)

    def _query_payment(self, intent):
        if self.provider != 'momo':
            return super()._query_payment(intent)
        data = self._momo_query(intent.provider_ref)
        code = data.get('resultCode')
        # The answer carries no signature we can check (MoMo documents none for the v2 query): a paid answer is only
        # believed when it names this payment and this partner. An unknown order (code 42) or a payment in
        # progress means "nothing yet".
        if code == RESULT_PAID and (str(data.get('orderId')) != intent.provider_ref
                                    or data.get('partnerCode') != self.momo_partner_code):
            raise UserError(_("MoMo answered about another payment (%s).", data.get('orderId')))
        return {
            'paid': code == RESULT_PAID,
            'amount': int(data.get('amount') or 0) if code == RESULT_PAID else 0,
            'txn_id': str(data['transId']) if code == RESULT_PAID and data.get('transId') else None,
            'cancelled': code in RESULT_CANCELLED,
        }

    def _vn_check_credentials(self):
        if self.provider != 'momo':
            return super()._vn_check_credentials()
        # An unknown order (42) means MoMo accepted the partner code, the access key and the signature.
        data = self._momo_query(self._vn_new_reference())
        if data.get('resultCode') in (RESULT_PAID, RESULT_ORDER_UNKNOWN):
            return [('ok', _("MoMo accepted the Partner Code, the Access Key and the Secret Key."))]
        return [('fail', _("MoMo refused the check: %s (code %s). Check the Partner Code, the Access Key, the Secret "
                           "Key and the Sandbox switch (a sandbox partner code does not work on the production URL).",
                           data.get('message'), data.get('resultCode')))]

    @api.constrains('momo_api_url')
    def _check_momo_urls_are_https(self):
        """A custom gateway URL must be HTTPS: some answers of the gateway carry no signature, TLS is what
        authenticates them, and the payment page gets the customer's card or wallet."""
        for record in self.sudo():
            for name in ('momo_api_url',):
                url = record[name]
                if url and (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname):
                    raise ValidationError(_("%(field)s must be an https:// address.",
                                            field=record._fields[name].string))

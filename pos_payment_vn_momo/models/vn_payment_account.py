import time
import uuid

import requests
from odoo import _, fields, models
from odoo.exceptions import UserError

from .. import utils

SANDBOX_URL = 'https://test-payment.momo.vn'
PRODUCTION_URL = 'https://payment.momo.vn'
TIMEOUT = 30  # MoMo asks for at least 30 s on every call.

# resultCode of a payment that did not happen and cannot be retried on this link.
RESULT_PAID = 0
RESULT_CANCELLED = (1003, 1005, 1006)  # cancelled, expired, refused by the customer


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('momo', 'MoMo')], ondelete={'momo': 'cascade'})
    momo_partner_code = fields.Char(string="Partner Code", groups='base.group_system')
    momo_access_key = fields.Char(string="Access Key", groups='base.group_system')
    momo_secret_key = fields.Char(string="Secret Key", groups='base.group_system')
    momo_sandbox = fields.Boolean(string="Sandbox", default=True, groups='base.group_system')
    momo_api_url = fields.Char(string="API URL", groups='base.group_system')

    def _compute_webhook_url(self):
        super()._compute_webhook_url()
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for account in self.filtered(lambda a: a.provider == 'momo'):
            # MoMo takes the IPN URL in every payment request, so each account has its own.
            account.webhook_url = f"{base}/vn_pay/momo/{account.id}/ipn" if account.id else False

    # ---- helpers --------------------------------------------------------------

    def _momo_api_url(self):
        self.ensure_one()
        return self.momo_api_url or (SANDBOX_URL if self.momo_sandbox else PRODUCTION_URL)

    def _momo_request(self, path, body):
        self.ensure_one()
        try:
            response = requests.post(self._momo_api_url() + path, json=body, timeout=TIMEOUT)
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError(response.text[:100])
        except (requests.RequestException, ValueError) as error:
            raise UserError(_("MoMo is not reachable: %s", error)) from error
        return data

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'momo':
            return super()._create_payment(intent)
        # Millisecond clock: unique per partner code even when a test and a production database share it.
        order_id = f"P{int(time.time() * 1000)}"
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        body = {
            'partnerCode': self.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'amount': str(intent.amount),
            'orderId': order_id,
            'orderInfo': f"Thanh toan POS {intent.pos_order_ref or order_id}",
            'redirectUrl': f"{base_url}/vn_pay/momo/{self.id}/return",
            'ipnUrl': f"{base_url}/vn_pay/momo/{self.id}/ipn",
            'requestType': 'captureWallet',
            'extraData': '',
            'lang': 'vi',
        }
        body['signature'] = utils.sign_create(body, self.momo_access_key, self.momo_secret_key)
        data = self._momo_request('/v2/gateway/api/create', body)
        if data.get('resultCode') != RESULT_PAID or not (data.get('qrCodeUrl') or data.get('payUrl')):
            raise UserError(_("MoMo refused the payment: %s (code %s)", data.get('message'), data.get('resultCode')))
        intent.write({
            'provider_ref': order_id,
            'checkout_url': data.get('payUrl'),
            # The QR of the MoMo app scanner; the web payment page is the fallback.
            'qr_code': data.get('qrCodeUrl') or data.get('payUrl'),
        })

    def _cancel_payment(self, intent):
        """MoMo has no call to revoke a payment request: it expires by itself, and a payment that still
        arrives after the cashier cancelled is kept visible by the intent as a mismatch."""
        if self.provider != 'momo':
            return super()._cancel_payment(intent)

    def _query_payment(self, intent):
        if self.provider != 'momo':
            return super()._query_payment(intent)
        body = {
            'partnerCode': self.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'orderId': intent.provider_ref,
            'lang': 'vi',
        }
        body['signature'] = utils.sign_query(body, self.momo_access_key, self.momo_secret_key)
        data = self._momo_request('/v2/gateway/api/query', body)
        code = data.get('resultCode')
        # shortcut: the answer is believed without a signature (it comes over TLS from MoMo's host, like
        # the PayOS status call); an unknown order (code 42) or a payment in progress means "nothing yet".
        return {
            'paid': code == RESULT_PAID,
            'amount': int(data.get('amount') or 0) if code == RESULT_PAID else 0,
            'txn_id': str(data['transId']) if code == RESULT_PAID and data.get('transId') else None,
            'cancelled': code in RESULT_CANCELLED,
        }

    def _verify_webhook(self, payload, headers, raw_body):
        if self.provider != 'momo':
            return super()._verify_webhook(payload, headers, raw_body)
        return False  # MoMo calls the IPN route of this adapter, never the generic JSON webhook.

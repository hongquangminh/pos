import json
import time
import uuid

import requests
from odoo import _, fields, models
from odoo.exceptions import UserError

from .. import utils

# shortcut: hosts built from the pattern on ShopeePay's Get Started page (api.uat.wallet.airpay.<region>);
# ShopeePay does not print the Vietnam ones. Each account can override them.
TEST_URL = 'https://api.uat.wallet.airpay.vn'
LIVE_URL = 'https://api.wallet.airpay.vn'
TIMEOUT = 10
# shortcut: fixed QR lifetime (VN allows up to 3600 s), make it a field on the account if stores need others.
QR_LIFETIME = 900
PAYMENT_TRANSACTION_TYPE = 13

# Transaction status of a Check Transaction Status answer (ShopeePay "Common Objects").
STATUS_SUCCESSFUL = 3
STATUS_CLOSED = (4, 6, 7)  # failed, expired, invalidated
# Check Transaction Status result codes: 4 = no transaction yet (QR not scanned), 5 = still processing.
ERRCODE_NOT_FOUND, ERRCODE_PROCESSING = 4, 5


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('shopeepay', 'ShopeePay')], ondelete={'shopeepay': 'cascade'})
    shopeepay_client_id = fields.Char(string="Client ID", groups='base.group_system')
    shopeepay_secret_key = fields.Char(string="Secret Key", groups='base.group_system')
    shopeepay_merchant_ext_id = fields.Char(string="Merchant ID", groups='base.group_system')
    shopeepay_store_ext_id = fields.Char(string="Store ID", groups='base.group_system')
    shopeepay_sandbox = fields.Boolean(string="Sandbox", default=True, groups='base.group_system')
    shopeepay_api_url = fields.Char(string="API URL", groups='base.group_system')

    # ---- HTTP -----------------------------------------------------------------

    def _shopeepay_url(self):
        self.ensure_one()
        return self.shopeepay_api_url or (TEST_URL if self.shopeepay_sandbox else LIVE_URL)

    def _shopeepay_request(self, path, payload):
        """POST a signed JSON body. The answer is returned as is: the caller reads `errcode`."""
        self.ensure_one()
        body = json.dumps({'request_id': uuid.uuid4().hex, **payload}, separators=(',', ':'))
        try:
            response = requests.post(
                self._shopeepay_url() + path, data=body.encode(), timeout=TIMEOUT,
                headers={
                    'Content-Type': 'application/json',
                    'X-Airpay-ClientId': self.shopeepay_client_id or '',
                    'X-Airpay-Req-H': utils.sign(body, self.shopeepay_secret_key or ''),
                })
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError(response.text[:100])
        except (requests.RequestException, ValueError) as error:
            raise UserError(_("ShopeePay is not reachable: %s", error)) from error
        return data

    def _shopeepay_ids(self):
        return {'merchant_ext_id': self.shopeepay_merchant_ext_id, 'store_ext_id': self.shopeepay_store_ext_id}

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'shopeepay':
            return super()._create_payment(intent)
        # Millisecond clock: unique per merchant even when a test and a production database share it.
        reference = f"P{int(time.time() * 1000)}"
        data = self._shopeepay_request('/v3/merchant-host/qr/create', {
            'amount': utils.to_units(intent.amount),
            'currency': 'VND',
            'payment_reference_id': reference,
            'qr_validity_period': QR_LIFETIME,
            **self._shopeepay_ids(),
        })
        if data.get('errcode') != 0 or not data.get('qr_content'):
            raise UserError(_("ShopeePay refused the request: %s", data.get('debug_msg') or data.get('errcode')))
        intent.write({'provider_ref': reference, 'qr_code': data['qr_content']})

    def _cancel_payment(self, intent):
        if self.provider != 'shopeepay':
            return super()._cancel_payment(intent)
        data = self._shopeepay_request('/v3/merchant-host/qr/invalidate', {
            'payment_reference_id': intent.provider_ref, **self._shopeepay_ids()})
        if data.get('errcode') != 0:
            # E.g. 1901 "cannot be invalidated" (already paid or expired): the base asks the status next.
            raise UserError(_("ShopeePay refused the request: %s", data.get('debug_msg') or data.get('errcode')))

    def _query_payment(self, intent):
        if self.provider != 'shopeepay':
            return super()._query_payment(intent)
        data = self._shopeepay_request('/v3/merchant-host/transaction/check', {
            'reference_id': intent.provider_ref,
            'transaction_type': PAYMENT_TRANSACTION_TYPE,
            'amount': utils.to_units(intent.amount),
            **self._shopeepay_ids(),
        })
        pending = {'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False}
        if data.get('errcode') in (ERRCODE_NOT_FOUND, ERRCODE_PROCESSING):
            return pending
        if data.get('errcode') != 0:
            raise UserError(_("ShopeePay refused the request: %s", data.get('debug_msg') or data.get('errcode')))
        transaction = data.get('transaction') or {}
        status = transaction.get('status')
        if status == STATUS_SUCCESSFUL:
            return {'paid': True, 'amount': utils.from_units(transaction.get('amount')),
                    'txn_id': transaction.get('transaction_sn'), 'cancelled': False}
        return {**pending, 'cancelled': status in STATUS_CLOSED}

    def _verify_webhook(self, payload, headers, raw_body):
        if self.provider != 'shopeepay':
            return super()._verify_webhook(payload, headers, raw_body)
        return False  # ShopeePay calls the route of this adapter, which authenticates by asking ShopeePay.

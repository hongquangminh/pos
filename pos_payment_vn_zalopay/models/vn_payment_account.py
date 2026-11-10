import json
import time

import requests
from odoo import _, fields, models
from odoo.exceptions import UserError

from .. import utils

SANDBOX_API_URL = 'https://sb-openapi.zalopay.vn'
PRODUCTION_API_URL = 'https://openapi.zalopay.vn'
TIMEOUT = 10

# return_code of Create Order / Query Order.
RETURN_SUCCESS = 1


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('zalopay', 'ZaloPay')], ondelete={'zalopay': 'cascade'})
    zalopay_app_id = fields.Char(string="App ID", groups='base.group_system')
    zalopay_key1 = fields.Char(string="Key 1", groups='base.group_system')
    zalopay_key2 = fields.Char(string="Key 2", groups='base.group_system')
    zalopay_sandbox = fields.Boolean(string="Sandbox", default=True, groups='base.group_system')
    zalopay_api_url = fields.Char(string="API URL", groups='base.group_system')

    def _compute_webhook_url(self):
        super()._compute_webhook_url()
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for account in self.filtered(lambda a: a.provider == 'zalopay'):
            # ZaloPay answers `return_code`, not the generic `success`: it has a route of its own.
            account.webhook_url = f"{base}/vn_pay/zalopay/{account.id}/callback" if account.id else False

    # ---- HTTP -----------------------------------------------------------------

    def _zalopay_api_url(self):
        self.ensure_one()
        return (self.zalopay_api_url or (SANDBOX_API_URL if self.zalopay_sandbox else PRODUCTION_API_URL)).rstrip('/')

    def _zalopay_request(self, path, payload):
        self.ensure_one()
        try:
            response = requests.post(self._zalopay_api_url() + path, data=payload, timeout=TIMEOUT)
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError(response.text[:100])
        except (requests.RequestException, ValueError) as error:
            raise UserError(_("ZaloPay is not reachable: %s", error)) from error
        return body

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'zalopay':
            return super()._create_payment(intent)
        now_ms = int(time.time() * 1000)
        # `yymmdd_` in GMT+7, then the millisecond clock: unique per app even when a test and a production
        # database share it. The website app uses the microsecond clock, so the two never collide.
        app_trans_id = f"{utils.vn_day(fields.Datetime.now())}_{now_ms}"
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        order = {
            'app_id': self.zalopay_app_id,
            'app_user': 'pos',
            'app_trans_id': app_trans_id,
            'app_time': now_ms,
            'amount': intent.amount,
            'item': '[]',
            'embed_data': '{}',
            'description': f"Thanh toan POS {intent.pos_order_ref or app_trans_id}"[:256],
            'bank_code': '',
            'callback_url': f"{base_url}/vn_pay/zalopay/{self.id}/callback",
        }
        order['mac'] = utils.sign_create(
            order['app_id'], app_trans_id, order['app_user'], order['amount'], order['app_time'],
            order['embed_data'], order['item'], self.zalopay_key1)
        data = self._zalopay_request('/v2/create', order)
        if data.get('return_code') != RETURN_SUCCESS:
            raise UserError(_("ZaloPay refused the payment: %s", data.get('sub_return_message') or data))
        order_url = data.get('order_url')
        intent.write({
            'provider_ref': app_trans_id,
            'checkout_url': order_url,
            # shortcut: without the NAPAS VietQR product ZaloPay returns no `qr_code`; the order link then opens
            # in the ZaloPay app only. Upgrade when a store has the VietQR product disabled.
            'qr_code': data.get('qr_code') or order_url,
        })

    def _cancel_payment(self, intent):
        """ZaloPay has no cancel API: the order expires by itself after 15 minutes. A payment that still arrives
        after the cashier cancelled is recorded as a `mismatch` and the cashier is alerted."""
        if self.provider != 'zalopay':
            return super()._cancel_payment(intent)

    def _query_payment(self, intent):
        if self.provider != 'zalopay':
            return super()._query_payment(intent)
        payload = {
            'app_id': self.zalopay_app_id,
            'app_trans_id': intent.provider_ref,
            'mac': utils.sign_query(self.zalopay_app_id, intent.provider_ref, self.zalopay_key1),
        }
        data = self._zalopay_request('/v2/query', payload)
        paid = data.get('return_code') == RETURN_SUCCESS
        # Never `cancelled`: "failed" can be a card the customer retries on the same order within 15 minutes.
        # The intent expires through the base cron.
        return {
            'paid': paid,
            'amount': int(data.get('amount') or 0) if paid else 0,
            'txn_id': str(data['zp_trans_id']) if paid and data.get('zp_trans_id') else None,
            'cancelled': False,
        }

    def _verify_webhook(self, payload, headers, raw_body):
        if self.provider != 'zalopay':
            return super()._verify_webhook(payload, headers, raw_body)
        return False  # ZaloPay calls the callback route of this adapter, never the generic JSON webhook.

    def _zalopay_parse_callback(self, payload):
        """`{'provider_ref', 'txn_id', 'amount'}` of an authentic order callback, else None."""
        self.ensure_one()
        if (not isinstance(payload, dict) or payload.get('type', 1) not in (1, '1')
                or not utils.verify_callback(payload.get('data'), payload.get('mac'), self.zalopay_key2)):
            return None
        try:
            data = json.loads(payload['data'])
            if str(data['app_id']) != str(self.zalopay_app_id):
                return None
            return {
                'provider_ref': data['app_trans_id'],
                'txn_id': str(data['zp_trans_id']),
                'amount': int(data['amount']),
            }
        except (ValueError, KeyError, TypeError):
            return None

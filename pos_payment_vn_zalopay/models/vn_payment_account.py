import json
import time
from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import utils

SANDBOX_API_URL = 'https://sb-openapi.zalopay.vn'
PRODUCTION_API_URL = 'https://openapi.zalopay.vn'
TIMEOUT = 10

# return_code of Create Order / Query Order.
RETURN_SUCCESS = 1
SIGNATURE_REFUSED = -402  # sub_return_code of an invalid `mac`


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('zalopay', 'ZaloPay')], ondelete={'zalopay': 'cascade'})
    zalopay_app_id = fields.Char(string="App ID", groups='base.group_system')
    zalopay_key1 = fields.Char(string="Key 1", groups='base.group_system')
    zalopay_key2 = fields.Char(string="Key 2", groups='base.group_system')
    zalopay_sandbox = fields.Boolean(string="ZaloPay Sandbox", default=True, groups='base.group_system')
    zalopay_api_url = fields.Char(string="ZaloPay API URL", groups='base.group_system')

    def _compute_webhook_url(self):
        super()._compute_webhook_url()
        base = self._vn_base_url()
        for account in self.filtered(lambda a: a.provider == 'zalopay'):
            # ZaloPay answers `return_code`, not the generic `success`: it has a route of its own.
            account.webhook_url = f"{base}/vn_pay/zalopay/{account.id}/callback" if account.id else False

    # ---- HTTP -----------------------------------------------------------------

    def _zalopay_api_url(self):
        self.ensure_one()
        return (self.zalopay_api_url or (SANDBOX_API_URL if self.zalopay_sandbox else PRODUCTION_API_URL)).rstrip('/')

    def _zalopay_request(self, path, payload):
        self.ensure_one()
        return self._vn_http_json('ZaloPay', 'POST', self._zalopay_api_url() + path, timeout=TIMEOUT, data=payload)

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'zalopay':
            return super()._create_payment(intent)
        now_ms = int(time.time() * 1000)
        # `yymmdd_` in GMT+7, then the millisecond clock: unique per app even when a test and a production
        # database share it. The website app uses the microsecond clock, so the two never collide.
        app_trans_id = f"{utils.vn_day(fields.Datetime.now())}_{now_ms}"
        base_url = self._vn_base_url()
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

    def _zalopay_query(self, app_trans_id):
        return self._zalopay_request('/v2/query', {
            'app_id': self.zalopay_app_id,
            'app_trans_id': app_trans_id,
            'mac': utils.sign_query(self.zalopay_app_id, app_trans_id, self.zalopay_key1),
        })

    def _query_payment(self, intent):
        if self.provider != 'zalopay':
            return super()._query_payment(intent)
        data = self._zalopay_query(intent.provider_ref)
        paid = data.get('return_code') == RETURN_SUCCESS
        # Never `cancelled`: "failed" can be a card the customer retries on the same order within 15 minutes.
        # The intent expires through the base cron.
        return {
            'paid': paid,
            'amount': int(data.get('amount') or 0) if paid else 0,
            'txn_id': str(data['zp_trans_id']) if paid and data.get('zp_trans_id') else None,
            'cancelled': False,
        }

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

    def _vn_check_credentials(self):
        if self.provider != 'zalopay':
            return super()._vn_check_credentials()
        checks = []
        if not self.zalopay_key2:
            checks.append(('fail', _("Key 2 is empty: every ZaloPay callback is rejected.")))
        # Querying an order that does not exist: whatever ZaloPay answers, an invalid signature means App ID or
        # Key 1 is wrong. Key 2 only signs the callback, so only a real callback can prove it.
        data = self._zalopay_query(f"{utils.vn_day(fields.Datetime.now())}_check{int(time.time() * 1000)}")
        if data.get('sub_return_code') == SIGNATURE_REFUSED:
            return checks + [('fail', _("ZaloPay refused the signature: check the App ID, Key 1 and the Sandbox "
                                        "switch (a sandbox app does not work on the production URL)."))]
        return checks + [('ok', _("ZaloPay accepted the App ID and Key 1 (it answered: %s).",
                                  data.get('sub_return_message') or data.get('return_message')))]

    @api.constrains('zalopay_api_url')
    def _check_zalopay_urls_are_https(self):
        """A custom gateway URL must be HTTPS: some answers of the gateway carry no signature, TLS is what
        authenticates them, and the payment page gets the customer's card or wallet."""
        for record in self.sudo():
            for name in ('zalopay_api_url',):
                url = record[name]
                if url and (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname):
                    raise ValidationError(_("%(field)s must be an https:// address.",
                                            field=record._fields[name].string))

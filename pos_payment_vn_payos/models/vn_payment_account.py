import time

import requests
from odoo import _, fields, models
from odoo.exceptions import UserError

from .. import utils

PAYOS_URL = 'https://api-merchant.payos.vn'
TIMEOUT = 10
# shortcut: fixed link lifetime, make it a field on the account if stores need different values.
LINK_LIFETIME = 15 * 60


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('payos', 'PayOS')], ondelete={'payos': 'cascade'})
    payos_client_id = fields.Char(groups='base.group_system')
    payos_api_key = fields.Char(groups='base.group_system')
    payos_checksum_key = fields.Char(groups='base.group_system')

    # ---- HTTP -----------------------------------------------------------------

    def _payos_request(self, method, path, payload=None):
        self.ensure_one()
        try:
            response = requests.request(
                method, PAYOS_URL + path, json=payload, timeout=TIMEOUT,
                headers={'x-client-id': self.payos_client_id, 'x-api-key': self.payos_api_key})
            body = response.json()
        except (requests.RequestException, ValueError) as error:
            raise UserError(_("PayOS is not reachable: %s", error)) from error
        if body.get('code') != '00':
            raise UserError(_("PayOS refused the request: %s", body.get('desc') or response.status_code))
        return body.get('data') or {}

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'payos':
            return super()._create_payment(intent)
        # Millisecond clock: unique per channel even when a test and a production database share it.
        order_code = int(time.time() * 1000)
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        # 9 characters when the bank account is not linked through PayOS. The tail of the millisecond clock
        # repeats only every ~17 minutes, longer than a link lives, so live payments never share a memo.
        description = f"POS{order_code % 10**6:06d}"
        payload = {
            'orderCode': order_code,
            'amount': intent.amount,
            'description': description,
            'returnUrl': f"{base_url}/pos/ui",
            'cancelUrl': f"{base_url}/pos/ui",
            'expiredAt': int(time.time()) + LINK_LIFETIME,
        }
        payload['signature'] = utils.sign_payment_request(
            payload['amount'], payload['cancelUrl'], payload['description'],
            payload['orderCode'], payload['returnUrl'], self.payos_checksum_key)
        data = self._payos_request('POST', '/v2/payment-requests', payload)
        intent.write({
            'provider_ref': str(order_code),
            'checkout_url': data.get('checkoutUrl'),
            'qr_code': data.get('qrCode'),
        })

    def _cancel_payment(self, intent):
        if self.provider != 'payos':
            return super()._cancel_payment(intent)
        self._payos_request('POST', f"/v2/payment-requests/{intent.provider_ref}/cancel",
                            {'cancellationReason': 'Cancelled from POS'})

    def _query_payment(self, intent):
        if self.provider != 'payos':
            return super()._query_payment(intent)
        data = self._payos_request('GET', f"/v2/payment-requests/{intent.provider_ref}")
        amount_paid = int(data.get('amountPaid') or 0)
        return {
            'paid': amount_paid > 0,
            'amount': amount_paid,
            'txn_id': None,
            'cancelled': data.get('status') in ('CANCELLED', 'EXPIRED'),
        }

    def _verify_webhook(self, payload, headers, raw_body):
        if self.provider != 'payos':
            return super()._verify_webhook(payload, headers, raw_body)
        return utils.verify_webhook(payload, self.payos_checksum_key)

    def _parse_webhook(self, payload):
        if self.provider != 'payos':
            return super()._parse_webhook(payload)
        data = payload['data']
        if payload.get('code') != '00' or data.get('code') != '00':
            return None
        return {
            'provider_ref': str(data['orderCode']),
            'txn_id': data.get('reference') or data.get('paymentLinkId'),
            'amount': int(data['amount']),
        }

    # ---- UI -------------------------------------------------------------------

    def action_payos_register_webhook(self):
        self.ensure_one()
        self._payos_request('POST', '/confirm-webhook', {'webhookUrl': self.webhook_url})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'message': _("Webhook registered: %s", self.webhook_url), 'type': 'success'},
        }

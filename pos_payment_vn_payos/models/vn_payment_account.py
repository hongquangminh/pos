import time
from contextlib import suppress

from odoo import _, fields, models
from odoo.exceptions import UserError

from .. import utils

PAYOS_URL = 'https://api-merchant.payos.vn'
TIMEOUT = 10
# shortcut: fixed link lifetime, make it a field on the account if stores need different values.
LINK_LIFETIME = 15 * 60
MIN_AMOUNT = 2000  # the smallest link PayOS accepts


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('payos', 'PayOS')], ondelete={'payos': 'cascade'})
    payos_client_id = fields.Char(groups='base.group_system')
    payos_api_key = fields.Char(groups='base.group_system')
    payos_checksum_key = fields.Char(groups='base.group_system')

    # ---- HTTP -----------------------------------------------------------------

    def _payos_request(self, method, path, payload=None, signed=False):
        """The `data` of a PayOS answer. `signed`: the answer decides a payment, so its `signature` (made with the
        checksum key, like a webhook's) must match, as PayOS's own SDK requires for payment-requests answers."""
        self.ensure_one()
        body = self._vn_http_json(
            'PayOS', method, PAYOS_URL + path, timeout=TIMEOUT, json=payload,
            headers={'x-client-id': self.payos_client_id, 'x-api-key': self.payos_api_key})
        if body.get('code') != '00':
            raise UserError(_("PayOS refused the request: %s", body.get('desc') or body.get('code')))
        if signed and not utils.verify_webhook(body, self.payos_checksum_key):
            raise UserError(_("PayOS answered with an invalid signature."))
        return body.get('data') or {}

    # ---- adapter hooks --------------------------------------------------------

    def _payos_link_payload(self, amount):
        """The signed body of a payment link request."""
        # Millisecond clock: unique per channel even when a test and a production database share it.
        order_code = int(time.time() * 1000)
        base_url = self._vn_base_url()
        # 9 characters when the bank account is not linked through PayOS. The tail of the millisecond clock
        # repeats only every ~17 minutes, longer than a link lives, so live payments never share a memo.
        description = f"POS{order_code % 10**6:06d}"
        payload = {
            'orderCode': order_code,
            'amount': amount,
            'description': description,
            'returnUrl': f"{base_url}/pos/ui",
            'cancelUrl': f"{base_url}/pos/ui",
            'expiredAt': int(time.time()) + LINK_LIFETIME,
        }
        payload['signature'] = utils.sign_payment_request(
            payload['amount'], payload['cancelUrl'], payload['description'],
            payload['orderCode'], payload['returnUrl'], self.payos_checksum_key)
        return payload

    def _create_payment(self, intent):
        if self.provider != 'payos':
            return super()._create_payment(intent)
        payload = self._payos_link_payload(intent.amount)
        data = self._payos_request('POST', '/v2/payment-requests', payload)
        intent.write({
            'provider_ref': str(payload['orderCode']),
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
        data = self._payos_request('GET', f"/v2/payment-requests/{intent.provider_ref}", signed=True)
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

    def _vn_check_credentials(self):
        if self.provider != 'payos':
            return super()._vn_check_credentials()
        # Creating a link is the only call that carries a signature made with the checksum key: it tests all three keys.
        # Nothing is paid; the link is cancelled at once (and expires by itself if that fails).
        payload = self._payos_link_payload(MIN_AMOUNT)
        self._payos_request('POST', '/v2/payment-requests', payload)
        with suppress(UserError):
            self._payos_request('POST', f"/v2/payment-requests/{payload['orderCode']}/cancel",
                                {'cancellationReason': 'Connection check'})
        return [('ok', _("PayOS accepted the Client ID, the API key and the checksum key (a test link was created "
                         "and cancelled; no payment was made)."))]

    # ---- UI -------------------------------------------------------------------

    def action_payos_register_webhook(self):
        self.ensure_one()
        self._payos_request('POST', '/confirm-webhook', {'webhookUrl': self.webhook_url})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'message': _("Webhook registered: %s", self.webhook_url), 'type': 'success'},
        }

import time

import requests
from odoo import _, fields, models
from odoo.exceptions import UserError


class VnPaymentAccount(models.Model):
    """One receiving account (one store / one provider channel). Adapters add their own
    credential fields and override the hooks below for their provider."""
    _name = 'vn.payment.account'
    _description = 'Vietnam QR Payment Receiving Account'

    name = fields.Char(required=True)
    provider = fields.Selection(selection=[], required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    webhook_url = fields.Char(compute='_compute_webhook_url')

    def _compute_webhook_url(self):
        base = self._vn_base_url()
        for account in self:
            account.webhook_url = f"{base}/vn_pay/{account.provider}/{account.id}/webhook" if account.id else False

    # Helpers shared by the adapters.

    def _vn_base_url(self):
        return self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')

    def _vn_new_reference(self):
        """`P` + millisecond clock: unique per provider channel even when a test and a production database share it."""
        return f"P{int(time.time() * 1000)}"

    def _vn_http_json(self, label, method, url, timeout=10, **kwargs):
        """Call a provider API and return its JSON object. Any network or format failure is a UserError
        ("<label> is not reachable"); judging the answer's own status fields is left to the adapter."""
        try:
            response = getattr(requests, method.lower())(url, timeout=timeout, **kwargs)
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError(response.text[:100])
        except (requests.RequestException, ValueError) as error:
            raise UserError(_("%s is not reachable: %s", label, error)) from error
        return data

    # Adapter hooks. Each adapter checks `self.provider` and falls back to super().

    def _create_payment(self, intent):
        """Create the provider payment. Must set provider_ref, qr_code and checkout_url on the intent."""
        raise NotImplementedError(self.provider)

    def _cancel_payment(self, intent):
        raise NotImplementedError(self.provider)

    def _query_payment(self, intent):
        """Return {'paid': bool, 'amount': int, 'txn_id': str|None, 'cancelled': bool}."""
        raise NotImplementedError(self.provider)

    def _verify_webhook(self, payload, headers, raw_body):
        """Return True only when the webhook is authentic. Adapters whose provider calls a route of its own
        (not the generic JSON webhook) keep this default: the generic route then rejects everything."""
        return False

    def _parse_webhook(self, payload):
        """Return {'provider_ref': str, 'txn_id': str, 'amount': int} for a successful payment, else None."""
        return None

    def _known_provider_ref(self, codes):
        """Of the codes read from a transfer memo, the one of a payment of this account (else the first)."""
        self.ensure_one()
        known = self.env['vn.payment.intent'].sudo().search(
            [('account_id', '=', self.id), ('provider_ref', 'in', codes)], limit=1)
        return known.provider_ref or (codes[0] if codes else None)

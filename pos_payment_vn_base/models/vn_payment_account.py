from odoo import fields, models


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
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for account in self:
            account.webhook_url = f"{base}/vn_pay/{account.provider}/{account.id}/webhook" if account.id else False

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
        """Return True only when the webhook is authentic."""
        raise NotImplementedError(self.provider)

    def _parse_webhook(self, payload):
        """Return {'provider_ref': str, 'txn_id': str, 'amount': int} for a successful payment, else None."""
        raise NotImplementedError(self.provider)

    def _known_provider_ref(self, codes):
        """Of the codes read from a transfer memo, the one of a payment of this account (else the first)."""
        self.ensure_one()
        known = self.env['vn.payment.intent'].sudo().search(
            [('account_id', '=', self.id), ('provider_ref', 'in', codes)], limit=1)
        return known.provider_ref or (codes[0] if codes else None)

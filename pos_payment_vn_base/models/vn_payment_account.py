import time

import requests
from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import file_open
from odoo.tools.binary import BinaryBytes

from .. import vietqr


class VnPaymentAccount(models.Model):
    """One receiving account (one store / one provider channel). Adapters add their own
    credential fields and override the hooks below for their provider."""
    _name = 'vn.payment.account'
    _description = 'Vietnam QR Payment Receiving Account'

    name = fields.Char(required=True)
    provider = fields.Selection(selection=[], required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    user_ids = fields.Many2many(
        'res.users', 'vn_payment_account_user_rel', 'account_id', 'user_id', string='Restricted to Users',
        help="Empty: every Point of Sale user of the company can use this account and see its payments. "
             "Filled: only these users and Administrators (the way to keep one store's takings from the staff of "
             "another store of the same company; Odoo's own Point of Sale rules only separate companies).")
    webhook_url = fields.Char(compute='_compute_webhook_url')

    def _compute_webhook_url(self):
        base = self._vn_base_url()
        for account in self:
            account.webhook_url = f"{base}/vn_pay/{account.provider}/{account.id}/webhook" if account.id else False

    def _vn_check_user(self):
        """The `pos_*` RPCs work as sudo(), which skips the record rules: they call this to apply `user_ids`."""
        user = self.env.user
        if not user.has_group('base.group_system') and any(a.user_ids and user not in a.user_ids for a in self.sudo()):
            raise AccessError(_("You are not allowed to use this receiving account."))

    # Helpers shared by the adapters.

    def _vn_logo(self):
        """The logo (binary value) the adapter ships at `pos_payment_vn_<provider>/static/img/logo.png`, or False.
        A third-party adapter without that file can override this."""
        self.ensure_one()
        try:
            with file_open(f'pos_payment_vn_{self.provider}/static/img/logo.png', 'rb') as logo:
                return BinaryBytes(logo.read())
        except FileNotFoundError:
            return False

    def _vn_base_url(self):
        return self.env['ir.config_parameter'].sudo().get_str('web.base.url')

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

    def _vn_walk_once(self, since, walk):
        """The provider's transfers since `since`, to scan for one payment code. `walk(since)` is a generator of
        rows whose return value says whether it read the list to its end. Outside the polling cron the walk is
        lazy, so a match on the first page costs one call. In the cron it is made once per account: the cron asks
        the oldest intent first, so what it fetched covers the younger ones, and a failure is replayed instead of
        calling a provider that just refused (Casso allows 2 requests a minute). Only a complete walk is shared."""
        cache = self.env.context.get('vn_poll_cache')
        if cache is None:
            return walk(since)
        hit = cache.get(self.id)
        if hit and hit[0] <= since and hit[2]:
            if isinstance(hit[1], UserError):
                raise hit[1]
            return hit[1]
        complete = False

        def drain():
            nonlocal complete
            complete = yield from walk(since)

        try:
            rows = list(drain())
        except UserError as error:
            cache[self.id] = (since, error, True)
            raise
        cache[self.id] = (since, rows, complete)
        return rows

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

    def _vn_static_qr(self, intent, bank_bic, account_number, prefix, memo_prefix=''):
        """Give `intent` a static VietQR for adapters that only watch the bank account (SePay, Casso): a payment
        code unique among this account's intents (`provider_ref`) carried in the transfer memo, the amount fixed
        in the QR."""
        self.ensure_one()
        Intent = self.env['vn.payment.intent'].sudo()
        code = vietqr.new_code(prefix)
        while Intent.search_count([('account_id', '=', self.id), ('provider_ref', '=', code)], limit=1):
            code = vietqr.new_code(prefix)
        intent.write({
            'provider_ref': code,
            'qr_code': vietqr.build_vietqr(bank_bic, account_number, intent.amount, f"{memo_prefix}{code}"),
        })

    def _known_provider_ref(self, codes):
        """Of the codes read from a transfer memo, the one of a payment of this account (else the first)."""
        self.ensure_one()
        known = self.env['vn.payment.intent'].sudo().search(
            [('account_id', '=', self.id), ('provider_ref', 'in', codes)], limit=1)
        return known.provider_ref or (codes[0] if codes else None)

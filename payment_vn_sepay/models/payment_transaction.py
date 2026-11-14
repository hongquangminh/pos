from collections import defaultdict
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_sepay import const, utils

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    # The bank transaction id of the webhook that confirmed the payment, to tell a replay from a second transfer.
    sepay_txn_id = fields.Char(copy=False)
    sepay_last_check = fields.Datetime(copy=False)  # when the customer's "check now" last asked SePay

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to give the customer a payment code and send them to the QR page.

        SePay creates nothing on its side: the QR is built here, and the transfer is recognised later by
        its memo. The code is the only key the webhook and the cron have to find us.

        Note: self.ensure_one() from `_get_processing_values`
        """
        if self.provider_code != 'sepay':
            return super()._get_specific_rendering_values(processing_values)

        provider = self.provider_id
        if not provider.sepay_bank_id or not provider.sepay_account_number:
            self._set_error(_("The SePay receiving account needs a bank and an account number."))
            return {}
        self.provider_reference = provider._sepay_new_code()
        self._set_pending()  # Money is expected now, like a wire transfer.
        return {'api_url': self._sepay_get_page_url()}

    def _sepay_access_token(self):
        self.ensure_one()
        return payment_utils.generate_access_token(self.id, self.reference, self.amount, env=self.env)

    def _sepay_get_page_url(self):
        self.ensure_one()
        return f'/payment/sepay/pay/{self.id}/{self._sepay_access_token()}'

    def _sepay_get_memo(self):
        self.ensure_one()
        code = self.provider_reference
        return f"SEVQR {code}" if self.provider_id.sepay_sevqr else code

    def _sepay_get_qr_payload(self):
        self.ensure_one()
        provider = self.provider_id
        return utils.build_vietqr(
            provider.sepay_bank_id.bic, provider.sepay_account_number, int(round(self.amount)), self._sepay_get_memo())

    # === SYNC WITH SEPAY === #

    def _sepay_sync(self):
        """Ask SePay whether the transfer arrived and process it. Webhook fallback; needs an API token.

        :raise ValidationError: If SePay cannot be reached or refuses.
        """
        self.ensure_one()
        data = self.provider_id._sepay_find_transfer(self)
        if data:
            self._record(data)

    def _sepay_sync_throttled(self):
        """`_sepay_sync` for the public "check now" button: no more than once per `CHECK_INTERVAL_SECONDS`."""
        self.ensure_one()
        now = fields.Datetime.now()
        last = self.sepay_last_check
        if last and now - last < timedelta(seconds=const.CHECK_INTERVAL_SECONDS):
            return
        # shortcut: two simultaneous clicks can both pass, the page sends one at a time; lock the row if it matters.
        self.with_context(payment_safe_write=True).sepay_last_check = now
        self._sepay_sync()

    @api.model
    def _cron_sepay_sync_pending(self):
        """Ask SePay about the pending payments (a lost webhook), and cancel the ones nobody paid."""
        now = fields.Datetime.now()
        lifetime = timedelta(hours=const.PENDING_LIFETIME_HOURS)
        pending = self.search([
            ('provider_code', '=', 'sepay'), ('state', '=', 'pending'), ('provider_reference', '!=', False),
        ])
        for tx in pending.filtered(lambda tx: tx.create_date < now - lifetime):
            try:
                with self.env.cr.savepoint():
                    tx.with_context(payment_safe_write=True)._set_canceled(
                        _("The transfer did not arrive within %s hours.", const.PENDING_LIFETIME_HOURS))
            except Exception:
                _logger.exception("Unable to cancel SePay transaction %s", tx.reference)
        waiting = pending.filtered(lambda tx: now - lifetime <= tx.create_date < now - timedelta(minutes=2))
        for provider, txs in waiting.grouped('provider_id').items():
            if not provider.sudo().sepay_api_token:
                continue
            # One walk through the transfer list for all of them: a call per payment would pass the cron's time limit.
            since = fields.Datetime.to_datetime(min(txs.mapped('create_date'))) - timedelta(
                minutes=const.QUERY_MARGIN_MINUTES)
            amounts = defaultdict(list)
            try:
                for codes, amount in provider._sepay_transfers(since, const.CRON_QUERY_PAGES, 'cron'):
                    for code in codes:
                        amounts[code].append(amount)
            except Exception:
                _logger.exception("Unable to read the SePay transfers of provider %s", provider.id)
                continue
            for tx in txs:
                if tx.provider_reference not in amounts:
                    continue
                # Two transfers can carry one code (a customer who pays twice): the one that matches the amount wins.
                paid = amounts[tx.provider_reference]
                data = {'code': tx.provider_reference, 'amount': tx.amount if tx.amount in paid else paid[0]}
                try:
                    with self.env.cr.savepoint():
                        tx.with_company(tx.company_id)._record(data)
                except Exception:
                    _logger.exception("Unable to sync SePay transaction %s", tx.reference)

    # === PAYMENT DATA PROCESSING === #

    @api.model
    def _search_by_reference(self, provider_code, payment_data):
        """Override of `payment`: SePay only knows the memo, i.e. our code, saved as `provider_reference`."""
        if provider_code != 'sepay':
            return super()._search_by_reference(provider_code, payment_data)
        code = payment_data.get('code')
        if not code:
            _logger.warning("Received payment data from SePay with missing payment code")
            return self
        domain = [('provider_code', '=', 'sepay'), ('provider_reference', '=', code)]
        if payment_data.get('provider_id'):
            domain.append(('provider_id', '=', payment_data['provider_id']))
        tx = self.search(domain)
        if not tx:
            _logger.warning("No transaction found matching SePay payment code %s.", code)
        return tx

    def _extract_amount_data(self, payment_data):
        """Override of `payment`: a transfer is checked on what the bank received."""
        if self.provider_code != 'sepay':
            return super()._extract_amount_data(payment_data)
        return {'amount': payment_data.get('amount'), 'currency_code': const.SUPPORTED_CURRENCY, 'precision_digits': 0}

    def _sepay_amount_is_short(self, payment_data):
        """A payment again for an order already in `error` for a wrong amount must not turn it `done` for a moment."""
        amount = (self._extract_amount_data(payment_data) or {}).get('amount')
        return self.currency_id.compare_amounts(float(amount or 0), self.amount) != 0

    def _apply_updates(self, payment_data):
        """Override of `payment`: SePay only ever reports money that arrived."""
        if self.provider_code != 'sepay':
            return super()._apply_updates(payment_data)
        if self.state == 'error' and self._sepay_amount_is_short(payment_data):
            return  # a wrong amount is already in `error`; only a person can settle it
        self._set_done(extra_allowed_states=('cancel',))  # money received beats a cancelled payment

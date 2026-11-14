import re
import time
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_payos import const, utils
from odoo.addons.payment_vn_payos.controllers.main import PayosController
from odoo.exceptions import ValidationError
from odoo.tools import urls

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to create the PayOS payment link and return its URL.

        Note: self.ensure_one() from `_get_processing_values`
        """
        if self.provider_code != 'payos':
            return super()._get_specific_rendering_values(processing_values)

        payload = self._payos_prepare_payment_request_payload()
        try:
            data = self._send_api_request('POST', '/v2/payment-requests', json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}
        # Saved now: it is the only key the return URL, the webhook and the cron have to find us.
        self.provider_reference = str(payload['orderCode'])
        return {'api_url': data['checkoutUrl']}

    def _payos_prepare_payment_request_payload(self):
        """Build the payment-requests payload, signed with the provider's checksum key."""
        # Microsecond clock: unique per PayOS channel and below 2^53, the largest order code PayOS takes.
        # (The POS apps use the millisecond clock, so the two can never collide on a shared channel.)
        order_code = time.time_ns() // 1000
        return_url = urls.urljoin(self.provider_id.get_base_url(), PayosController._return_url)
        # PayOS shows at most 9 characters when the bank account is not linked through PayOS: keep the
        # tail of the reference, it is the part that tells two orders apart.
        description = re.sub(r'[^0-9A-Za-z]', '', self.reference)[-9:]
        payload = {
            'orderCode': order_code,
            'amount': int(round(self.amount)),
            'description': description,
            'returnUrl': return_url,
            'cancelUrl': return_url,
            'expiredAt': int(time.time()) + const.LINK_LIFETIME,
        }
        payload['signature'] = utils.sign_payment_request(
            payload['amount'], payload['cancelUrl'], payload['description'],
            payload['orderCode'], payload['returnUrl'], self.provider_id.payos_checksum_key)
        return payload

    # === SYNC WITH PAYOS === #

    def _payos_sync(self):
        """Ask PayOS for the status of the payment link and process it. Webhook fallback.

        :raise ValidationError: If PayOS cannot be reached or refuses.
        """
        self.ensure_one()
        data = self._send_api_request('GET', f'/v2/payment-requests/{self.provider_reference}')
        self._record(data)

    @api.model
    def _cron_payos_sync_pending(self):
        """Close what a lost webhook and an abandoned browser tab leave behind (paid but never
        confirmed, or expired and still pending)."""
        now = fields.Datetime.now()
        txs = self.search([
            ('provider_code', '=', 'payos'), ('state', 'in', ('draft', 'pending')),
            ('provider_reference', '!=', False),
            ('create_date', '<', now - timedelta(minutes=2)),
            ('create_date', '>', now - timedelta(days=3)),
        ], limit=100)
        for tx in txs:
            try:
                with self.env.cr.savepoint():
                    tx.with_company(tx.company_id)._payos_sync()
            except Exception:
                _logger.exception("Unable to sync PayOS transaction %s", tx.reference)

    # === PAYMENT DATA PROCESSING === #

    @api.model
    def _search_by_reference(self, provider_code, payment_data):
        """Override of `payment`: PayOS only knows our order code, saved as `provider_reference`."""
        if provider_code != 'payos':
            return super()._search_by_reference(provider_code, payment_data)
        order_code = payment_data.get('orderCode')
        if not order_code:
            _logger.warning("Received payment data from PayOS with missing order code")
            return self
        tx = self.search([('provider_code', '=', 'payos'), ('provider_reference', '=', str(order_code))])
        if not tx:
            _logger.warning("No transaction found matching PayOS order code %s.", order_code)
        return tx

    def _extract_amount_data(self, payment_data):
        """Override of `payment`: a paid link is checked on what was received, not on what was asked."""
        if self.provider_code != 'payos':
            return super()._extract_amount_data(payment_data)
        paid = payment_data.get('status') in (*const.PAID_STATUSES, 'UNDERPAID')
        amount = payment_data.get('amountPaid') if paid else payment_data.get('amount')
        return {'amount': amount, 'currency_code': const.SUPPORTED_CURRENCY, 'precision_digits': 0}

    def _payos_amount_is_short(self, payment_data):
        """A payment again for an order already in `error` for a wrong amount must not turn it `done` for a moment."""
        amount = (self._extract_amount_data(payment_data) or {}).get('amount')
        return self.currency_id.compare_amounts(float(amount or 0), self.amount) != 0

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != 'payos':
            return super()._apply_updates(payment_data)

        status = payment_data.get('status')
        if status in const.PENDING_STATUSES:
            self._set_pending()
        elif status in const.PAID_STATUSES:
            if self.state == 'error' and self._payos_amount_is_short(payment_data):
                return  # a wrong amount is already in `error`; only a person can settle it
            self._set_done(extra_allowed_states=('cancel',))  # money received beats a cancelled link
        elif status in const.CANCELLED_STATUSES:
            self._set_canceled(_("Cancelled payment with status: %s", status))
        else:  # UNDERPAID, FAILED or an unknown status: a person has to look at it.
            _logger.info("PayOS status %s for transaction %s.", status, self.reference)
            self._set_error(_("Received data with invalid payment status: %s.", status))

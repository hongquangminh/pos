import json
from datetime import timedelta
from urllib.parse import urlencode

from odoo import api, fields, models
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_shopeepay import const, utils
from odoo.addons.payment_vn_shopeepay.controllers.main import ShopeepayController
from odoo.exceptions import ValidationError
from odoo.tools import urls

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to create the ShopeePay checkout session and return its URL.

        Note: self.ensure_one() from `_get_processing_values`
        """
        if self.provider_code != 'shopeepay':
            return super()._get_specific_rendering_values(processing_values)

        payload = self._shopeepay_prepare_checkout_payload()
        try:
            data = self.provider_id._send_api_request(
                'POST', '/v1/checkout', data=json.dumps(payload, separators=(',', ':')),
                reference=self.reference)
        except ValidationError as error:
            self._set_error(str(error))
            return {}
        if not data.get('checkout_url') or not data.get('checkout_id'):
            self._set_error(self.env._("ShopeePay did not return a checkout page."))
            return {}
        # Saved now: it is the key the status check, the callback and the cron use.
        self.provider_reference = data['checkout_id']
        return {'api_url': data['checkout_url']}

    def _shopeepay_prepare_checkout_payload(self):
        provider = self.provider_id
        return_url = urls.urljoin(provider.get_base_url(), ShopeepayController._return_url)
        return {
            # Unique per attempt: Odoo gives every transaction its own reference (ShopeePay refuses repeats).
            'reference_id': self.reference,
            'merchant_ext_id': provider.shopeepay_merchant_ext_id,
            'store_ext_id': provider.shopeepay_store_ext_id,
            'amount': utils.to_units(self.amount),
            'currency': const.SUPPORTED_CURRENCY,
            'return_url': f"{return_url}?{urlencode({'reference_id': self.reference})}",
            'validity_period': const.CHECKOUT_LIFETIME,
        }

    # === SYNC WITH SHOPEEPAY === #

    @api.model
    def _shopeepay_find(self, payload):
        """The transaction a return URL or callback talks about, from whichever id it carries.

        The callback payload of the Checkout product is not published: look at the top level and at `data`.
        """
        sources = [payload] if isinstance(payload, dict) else []
        if sources and isinstance(payload.get('data'), dict):
            sources.append(payload['data'])
        for source in sources:
            if source.get('reference_id'):
                tx = self.search([
                    ('provider_code', '=', 'shopeepay'), ('reference', '=', str(source['reference_id']))], limit=1)
            elif source.get('checkout_id'):
                tx = self.search([
                    ('provider_code', '=', 'shopeepay'), ('provider_reference', '=', str(source['checkout_id']))],
                    limit=1)
            else:
                continue
            if tx:
                return tx
        _logger.warning("No transaction found for the ShopeePay data %s.", sources)
        return self

    def _shopeepay_sync(self):
        """Ask ShopeePay for the status of the checkout session and process it. Callback fallback.

        :raise ValidationError: If ShopeePay cannot be reached or refuses.
        """
        self.ensure_one()
        if not self.provider_reference:
            return  # The session was never created: nothing to ask.
        data = self.provider_id._send_api_request(
            'GET', f'/v1/checkout/{self.provider_reference}', reference=self.reference)
        self._process('shopeepay', {**data, 'reference_id': self.reference})

    @api.model
    def _cron_shopeepay_sync_pending(self):
        """Close what a lost callback and an abandoned browser tab leave behind (paid but never
        confirmed, or expired and still pending)."""
        now = fields.Datetime.now()
        txs = self.search([
            ('provider_code', '=', 'shopeepay'), ('state', 'in', ('draft', 'pending')),
            ('provider_reference', '!=', False),
            ('create_date', '<', now - timedelta(minutes=2)),
            ('create_date', '>', now - timedelta(days=3)),
        ], limit=100)
        for tx in txs:
            try:
                with self.env.cr.savepoint():
                    tx.with_company(tx.company_id)._shopeepay_sync()
            except Exception:
                _logger.exception("Unable to sync ShopeePay transaction %s", tx.reference)

    # === PAYMENT DATA PROCESSING === #

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment`: ShopeePay returns our reference as `reference_id`."""
        if provider_code != 'shopeepay':
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get('reference_id')

    def _extract_amount_data(self, payment_data):
        """Override of `payment`: no amount check.

        shortcut: the status answer of a checkout session has no documented amount field. The amount is the
        one of our own signed Create Checkout call and the status is read from the authenticated API, so
        ShopeePay can only have charged that amount. Check `checkout_details` once ShopeePay documents it.
        """
        if self.provider_code != 'shopeepay':
            return super()._extract_amount_data(payment_data)
        return None

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != 'shopeepay':
            return super()._apply_updates(payment_data)

        status = str(payment_data.get('status') or '').lower()
        if status in const.PENDING_STATUSES:
            self._set_pending()
        elif status in const.PAID_STATUSES:
            self._set_done(extra_allowed_states=('cancel',))  # money received beats a cancelled session
        elif status in const.CANCELLED_STATUSES:
            self._set_canceled(self.env._("Cancelled payment with status: %s", status))
        else:  # An unknown status: a person has to look at it.
            _logger.info("ShopeePay status %s for transaction %s.", status, self.reference)
            self._set_error(self.env._("Received data with invalid payment status: %s.", status))

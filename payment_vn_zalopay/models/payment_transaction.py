import json
import time
from datetime import timedelta
from urllib.parse import parse_qsl, urlsplit

import requests
from odoo import _, api, fields, models
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_zalopay import const, utils
from odoo.addons.payment_vn_zalopay.controllers.main import ZalopayController
from odoo.exceptions import ValidationError
from odoo.tools import urls

_logger = get_payment_logger(__name__)


def _outcome_unknown(error):
    """Whether the gateway may have handled the request that raised `error`.

    Core wraps a timeout, a lost connection and any HTTP error in the same `ValidationError`; the original exception
    stays in `__context__`. A timeout or an HTTP 5xx says nothing about the outcome, a 4xx is a refusal.
    """
    cause = error.__context__
    if isinstance(cause, requests.exceptions.HTTPError):
        return cause.response is not None and cause.response.status_code >= 500
    return isinstance(cause, (requests.exceptions.ConnectionError, requests.exceptions.Timeout))


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to create the ZaloPay order and return the gateway URL.

        Note: self.ensure_one() from `_get_processing_values`
        """
        if self.provider_code != 'zalopay':
            return super()._get_specific_rendering_values(processing_values)

        order = self._zalopay_prepare_order()
        try:
            data = self._send_api_request('POST', '/v2/create', data=order)
            if data.get('return_code') != const.RETURN_SUCCESS or not data.get('order_url'):
                raise ValidationError(_("ZaloPay refused the order: %s", data.get('sub_return_message') or data))
        except ValidationError as error:
            self._set_error(str(error))
            return {}
        # Saved now: it is the only key the return URL, the callback and the cron have to find us.
        self.provider_reference = order['app_trans_id']
        # A GET form drops the query string of its action (`?order=...`): it travels as hidden fields instead.
        url = urlsplit(data['order_url'])
        return {'api_url': url._replace(query='', fragment='').geturl(), 'params': dict(parse_qsl(url.query))}

    def _zalopay_prepare_order(self):
        """Build the Create Order request, signed with key1."""
        self.ensure_one()
        provider = self.provider_id
        # `yymmdd_` in GMT+7, then the microsecond clock: unique per app even when a test and a production
        # database share it. (The POS app uses the millisecond clock, so the two never collide.)
        app_trans_id = f"{utils.vn_day(fields.Datetime.now())}_{time.time_ns() // 1000}"
        base_url = provider.get_base_url()
        order = {
            'app_id': provider.zalopay_app_id,
            'app_user': 'odoo',
            'app_trans_id': app_trans_id,
            'app_time': int(time.time() * 1000),
            'amount': int(round(self.amount)),
            'item': '[]',
            # Back to the shop, signed with key2 in the query string ZaloPay appends.
            'embed_data': json.dumps({
                'redirecturl': urls.urljoin(base_url, ZalopayController._return_url),
                'preferred_payment_method': [],
            }, separators=(',', ':')),
            'description': f"Thanh toan {self.reference}"[:256],
            'bank_code': '',
            'callback_url': urls.urljoin(base_url, ZalopayController._callback_url),
        }
        order['mac'] = utils.sign_create(
            order['app_id'], order['app_trans_id'], order['app_user'], order['amount'], order['app_time'],
            order['embed_data'], order['item'], provider.zalopay_key1)
        return order

    # === REFUND === #

    def _send_refund_request(self):
        """Override of `payment` to refund the ZaloPay order (`/v2/refund`).

        ZaloPay only confirms that it received the request: the refund stays pending until
        `/v2/query_refund` says it is done (see `_zalopay_sync_refund`).

        Note: self.ensure_one() from `_refund`
        """
        if self.provider_code != 'zalopay':
            return super()._send_refund_request()

        provider = self.provider_id
        source = self.source_transaction_id
        # ZaloPay wants its own transaction id: the query API gives it back, so nothing is stored on our side.
        answer = provider._send_api_request('POST', '/v2/query', data={
            'app_id': provider.zalopay_app_id,
            'app_trans_id': source.provider_reference,
            'mac': utils.sign_query(provider.zalopay_app_id, source.provider_reference, provider.zalopay_key1),
        })
        if answer.get('return_code') != const.RETURN_SUCCESS or not answer.get('zp_trans_id'):
            raise ValidationError(_(
                "ZaloPay does not know a paid order for %(ref)s: %(message)s",
                ref=source.reference, message=answer.get('sub_return_message') or answer.get('return_message')))
        # `yymmdd_<app_id>_<unique>`, the format ZaloPay requires; the same id asks for the status later.
        self.provider_reference = (
            f"{utils.vn_day(fields.Datetime.now())}_{provider.zalopay_app_id}_{time.time_ns() // 1000}")
        amount = int(round(-self.amount))  # a refund transaction carries a negative amount
        description = f"Hoan tien {source.reference}"[:256]
        timestamp = int(time.time() * 1000)
        try:
            data = self._send_api_request('POST', '/v2/refund', data={
                'app_id': provider.zalopay_app_id,
                'm_refund_id': self.provider_reference,
                'zp_trans_id': answer['zp_trans_id'],
                'amount': amount,
                'timestamp': timestamp,
                'description': description,
                'mac': utils.sign_refund(
                    provider.zalopay_app_id, answer['zp_trans_id'], amount, description, timestamp,
                    provider.zalopay_key1),
            })
        except ValidationError as error:
            if not _outcome_unknown(error):
                raise
            # A refund cannot be rolled back and a second request may pay twice: never `error`, which invites a retry.
            _logger.warning("ZaloPay did not answer the refund of %s: %s", self.reference, error)
            self._set_pending(state_message=_(
                "ZaloPay did not answer the refund request: it may or may not have been made. "
                "Odoo asks ZaloPay again by itself; check the ZaloPay portal before refunding again."))
            return
        if data.get('return_code') not in (const.RETURN_SUCCESS, const.RETURN_PROCESSING):
            raise ValidationError(_(
                "ZaloPay refused the refund: %s", data.get('sub_return_message') or data.get('return_message')))
        self._set_pending()

    def _zalopay_sync_refund(self):
        """Ask ZaloPay for the status of the refund and close the refund transaction.

        :raise ValidationError: If ZaloPay cannot be reached or answers something unusable.
        """
        self.ensure_one()
        provider = self.provider_id
        timestamp = int(time.time() * 1000)
        data = self._send_api_request('POST', '/v2/query_refund', data={
            'app_id': provider.zalopay_app_id,
            'm_refund_id': self.provider_reference,
            'timestamp': timestamp,
            'mac': utils.sign_query_refund(
                provider.zalopay_app_id, self.provider_reference, timestamp, provider.zalopay_key1),
        })
        code = data.get('return_code')
        refund = self.with_context(payment_safe_write=True)  # the cron commits every refund on its own
        if code == const.RETURN_SUCCESS:
            refund._set_done()
        elif code == const.RETURN_PROCESSING or data.get('sub_return_code') in const.REFUND_PENDING_SUB_CODES:
            return  # still in progress: the cron asks again
        elif code == const.RETURN_FAILED:
            refund._set_error(_(
                "ZaloPay did not complete the refund: %s",
                data.get('sub_return_message') or data.get('return_message')))
        else:
            raise ValidationError(_("ZaloPay answered something unexpected."))

    # === SYNC WITH ZALOPAY === #

    def _zalopay_sync(self):
        """Ask ZaloPay for the status of the order and process it. Callback fallback.

        :raise ValidationError: If ZaloPay cannot be reached or answers something unusable.
        """
        self.ensure_one()
        provider = self.provider_id
        data = self._send_api_request('POST', '/v2/query', data={
            'app_id': provider.zalopay_app_id,
            'app_trans_id': self.provider_reference,
            'mac': utils.sign_query(provider.zalopay_app_id, self.provider_reference, provider.zalopay_key1),
        })
        if data.get('return_code') not in (const.RETURN_SUCCESS, const.RETURN_FAILED, const.RETURN_PROCESSING):
            raise ValidationError(_("ZaloPay answered something unexpected."))
        self._record({'app_trans_id': self.provider_reference, **data})

    @api.model
    def _cron_zalopay_sync_pending(self):
        """Close what a lost callback and an abandoned browser tab leave behind: paid but never confirmed,
        or never paid and past the order lifetime."""
        now = fields.Datetime.now()
        window = timedelta(minutes=const.LINK_LIFETIME_MINUTES + 5)
        txs = self.search([
            ('provider_code', '=', 'zalopay'), ('operation', '!=', 'refund'), ('state', 'in', ('draft', 'pending')),
            ('provider_reference', '!=', False),
            ('create_date', '<', now - timedelta(minutes=2)),
            ('create_date', '>', now - timedelta(days=3)),
        ], limit=100)
        for tx in txs:
            try:
                with self.env.cr.savepoint():
                    tx.with_company(tx.company_id)._zalopay_sync()
                    if tx.state in ('draft', 'pending') and tx.create_date < now - window:
                        tx.with_context(payment_safe_write=True)._set_canceled(
                            _("The payment window of ZaloPay elapsed."))
            except Exception:
                _logger.exception("Unable to sync ZaloPay transaction %s", tx.reference)
        # A refund is closed by ZaloPay, whenever it is done: no window, unlike an order nobody paid.
        refunds = self.search([
            ('provider_code', '=', 'zalopay'), ('operation', '=', 'refund'), ('state', '=', 'pending'),
            ('provider_reference', '!=', False),
        ], limit=100)
        for refund in refunds:
            try:
                with self.env.cr.savepoint():
                    refund.with_company(refund.company_id)._zalopay_sync_refund()
            except Exception:
                _logger.exception("Unable to sync ZaloPay refund %s", refund.reference)

    # === PAYMENT DATA PROCESSING === #

    @api.model
    def _search_by_reference(self, provider_code, payment_data):
        """Override of `payment`: ZaloPay only knows our `app_trans_id`, saved as `provider_reference`."""
        if provider_code != 'zalopay':
            return super()._search_by_reference(provider_code, payment_data)
        app_trans_id = payment_data.get('app_trans_id')
        if not app_trans_id:
            _logger.warning("Received payment data from ZaloPay with missing app_trans_id")
            return self
        tx = self.search([('provider_code', '=', 'zalopay'), ('provider_reference', '=', app_trans_id)])
        if not tx:
            _logger.warning("No transaction found matching ZaloPay reference %s.", app_trans_id)
        return tx

    def _extract_amount_data(self, payment_data):
        """Override of `payment`: only a paid order carries an amount, checked on what was received."""
        if self.provider_code != 'zalopay':
            return super()._extract_amount_data(payment_data)
        if payment_data.get('return_code') != const.RETURN_SUCCESS:
            return None
        return {'amount': payment_data.get('amount'), 'currency_code': const.SUPPORTED_CURRENCY,
                'precision_digits': 0}

    def _zalopay_amount_is_short(self, payment_data):
        """A payment again for an order already in `error` for a wrong amount must not turn it `done` for a moment."""
        amount = (self._extract_amount_data(payment_data) or {}).get('amount')
        return self.currency_id.compare_amounts(float(amount or 0), self.amount) != 0

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != 'zalopay':
            return super()._apply_updates(payment_data)

        return_code = payment_data.get('return_code')
        if return_code == const.RETURN_SUCCESS:
            if self.state == 'error' and self._zalopay_amount_is_short(payment_data):
                return  # a wrong amount is already in `error`; only a person can settle it
            self._set_done(extra_allowed_states=('cancel',))  # money received beats a cancelled order
        elif return_code in (const.RETURN_PROCESSING, const.RETURN_FAILED):
            # "Failed" can be a card the customer retries on the same order: the cron cancels it when the
            # order lifetime is over.
            self._set_pending()
        else:
            _logger.info("ZaloPay code %s for transaction %s.", return_code, self.reference)
            self._set_error(_("Received data with invalid payment status: %s.", return_code))

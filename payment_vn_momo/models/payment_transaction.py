import time
import uuid
from datetime import timedelta
from urllib.parse import parse_qsl, urlsplit

import requests
from odoo import _, api, fields, models
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_momo import const, utils
from odoo.addons.payment_vn_momo.controllers.main import MomoController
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
        """Override of `payment` to create the MoMo payment and return the URL of its page.

        Note: self.ensure_one() from `_get_processing_values`
        """
        if self.provider_code != 'momo':
            return super()._get_specific_rendering_values(processing_values)

        provider = self.provider_id
        # Saved now: it is the only key the return URL, the IPN and the cron have to find us.
        # Microsecond clock: unique per MoMo partner code even when a test and a production database share it.
        # (The POS app prefixes its order ids with `P`, so the two can never collide on a shared partner code.)
        self.provider_reference = str(time.time_ns() // 1000)
        base_url = provider.get_base_url()
        lang = (self.partner_lang or '').split('_')[0]
        payload = {
            'partnerCode': provider.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'amount': str(int(round(self.amount))),
            'orderId': self.provider_reference,
            'orderInfo': f"Thanh toan {self.reference}",
            'redirectUrl': urls.urljoin(base_url, MomoController._return_url),
            'ipnUrl': urls.urljoin(base_url, MomoController._ipn_url),
            'requestType': provider.momo_request_type,
            'extraData': '',
            'lang': 'vi' if lang in ('vi', '') else 'en',
        }
        payload['signature'] = utils.sign_create(payload, provider.momo_access_key, provider.momo_secret_key)
        try:
            data = self._send_api_request('POST', const.CREATE_ENDPOINT, json=payload)
            if not isinstance(data, dict) or data.get('resultCode') != const.RESULT_PAID or not data.get('payUrl'):
                raise ValidationError(_(
                    "MoMo refused the payment: %(message)s (code %(code)s)",
                    message=(data or {}).get('message'), code=(data or {}).get('resultCode')))
        except ValidationError as error:
            self._set_error(str(error))
            return {}
        # A GET form drops the query string of its action (`?t=...&s=...`): it travels as hidden fields instead.
        url = urlsplit(data['payUrl'])
        return {'api_url': url._replace(query='', fragment='').geturl(), 'params': dict(parse_qsl(url.query))}

    # === REFUND === #

    def _send_refund_request(self):
        """Override of `payment` to refund the MoMo payment (`/v2/gateway/api/refund`).

        Note: self.ensure_one() from `_refund`
        """
        if self.provider_code != 'momo':
            return super()._send_refund_request()

        provider = self.provider_id
        source = self.source_transaction_id
        # MoMo wants its own transaction id: the query API gives it back, so nothing is stored on our side.
        answer = source._momo_query()
        if answer.get('resultCode') != const.RESULT_PAID or not answer.get('transId'):
            raise ValidationError(_(
                "MoMo does not know a paid transaction for %(ref)s: %(message)s",
                ref=source.reference, message=answer.get('message')))
        # Own id per refund (`R` + microsecond clock): MoMo refuses to reuse an order id.
        self.provider_reference = f"R{time.time_ns() // 1000}"
        payload = {
            'partnerCode': provider.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'orderId': self.provider_reference,
            'amount': int(round(-self.amount)),  # a refund transaction carries a negative amount
            'transId': int(answer['transId']),
            'lang': 'vi',
            'description': f"Hoan tien {source.reference}",
        }
        payload['signature'] = utils.sign_refund(payload, provider.momo_access_key, provider.momo_secret_key)
        try:
            data = self._send_api_request('POST', const.REFUND_ENDPOINT, json=payload)
        except ValidationError as error:
            if not _outcome_unknown(error):
                raise
            # A refund cannot be rolled back and a second request may pay twice: never `error`, which invites a retry.
            _logger.warning("MoMo did not answer the refund of %s: %s", self.reference, error)
            self._set_pending(state_message=_(
                "MoMo did not answer the refund request: it may or may not have been made. "
                "Check it in the MoMo portal before refunding again."))
            return
        code = data.get('resultCode') if isinstance(data, dict) else None
        if code == const.RESULT_PAID:
            self._set_done()
        elif code in const.RESULTS_PENDING:
            # shortcut: no poll of the refund query API, a refund still in progress stays pending until
            # someone checks it in the MoMo portal. Upgrade when MoMo answers 7000 often.
            self._set_pending()
        else:
            raise ValidationError(_(
                "MoMo refused the refund: %(message)s (code %(code)s)",
                message=(data or {}).get('message'), code=code))

    def _momo_query(self):
        """Answer of the query API for this transaction."""
        self.ensure_one()
        provider = self.provider_id
        payload = {
            'partnerCode': provider.momo_partner_code,
            'requestId': uuid.uuid4().hex,
            'orderId': self.provider_reference,
            'lang': 'vi',
        }
        payload['signature'] = utils.sign_query(payload, provider.momo_access_key, provider.momo_secret_key)
        data = provider._send_api_request('POST', const.QUERY_ENDPOINT, json=payload)
        if not isinstance(data, dict):
            raise ValidationError(_("MoMo answered something unusable."))
        # The answer carries no signature we can check (MoMo documents none for the v2 query): a paid answer is only
        # believed when it names this payment and this partner, so it cannot confirm another order.
        if data.get('resultCode') == const.RESULT_PAID and (
                str(data.get('orderId')) != self.provider_reference
                or data.get('partnerCode') != provider.momo_partner_code):
            raise ValidationError(_("MoMo answered about another payment (%s).", data.get('orderId')))
        return data

    # === SYNC WITH MOMO === #

    def _momo_sync(self):
        """Ask MoMo for the status of the payment and process it. IPN fallback.

        :raise ValidationError: If MoMo cannot be reached or answers something unusable.
        """
        self.ensure_one()
        data = self._momo_query()
        if data.get('resultCode') is None:
            raise ValidationError(_("MoMo answered something unusable."))
        if data['resultCode'] not in (const.RESULT_PAID, *const.RESULTS_PENDING, *const.RESULTS_CANCELLED):
            # E.g. an unknown order: the customer never reached MoMo, nothing to process yet. A failed query
            # must not turn a transaction into an error: only the IPN and the return page can say that.
            _logger.info("MoMo query for %s: %s", self.reference, data)
            return
        # Same shape as a return URL / IPN, so one code path decides.
        self._process('momo', {
            'orderId': self.provider_reference, 'amount': data.get('amount'),
            'resultCode': data['resultCode'], 'transId': data.get('transId'),
        })

    @api.model
    def _cron_momo_sync_pending(self):
        """Close what a lost IPN and an abandoned browser tab leave behind: paid but never confirmed,
        or never paid and past the payment window."""
        now = fields.Datetime.now()
        window = timedelta(minutes=const.LINK_LIFETIME_MINUTES)
        txs = self.search([
            ('provider_code', '=', 'momo'), ('operation', '!=', 'refund'), ('state', 'in', ('draft', 'pending')),
            ('provider_reference', '!=', False),
            ('create_date', '<', now - timedelta(minutes=2)),
            ('create_date', '>', now - timedelta(days=3)),
        ], limit=100)
        for tx in txs:
            try:
                with self.env.cr.savepoint():
                    tx.with_company(tx.company_id)._momo_sync()
                    if tx.state in ('draft', 'pending') and tx.create_date < now - window:
                        tx._set_canceled(_("The payment window of MoMo elapsed."))
            except Exception:
                _logger.exception("Unable to sync MoMo transaction %s", tx.reference)

    # === PAYMENT DATA PROCESSING === #

    @api.model
    def _search_by_reference(self, provider_code, payment_data):
        """Override of `payment`: MoMo only knows our `orderId`, saved as `provider_reference`."""
        if provider_code != 'momo':
            return super()._search_by_reference(provider_code, payment_data)
        order_id = payment_data.get('orderId')
        if not order_id:
            _logger.warning("Received payment data from MoMo with missing orderId")
            return self
        tx = self.search([('provider_code', '=', 'momo'), ('provider_reference', '=', str(order_id))])
        if not tx:
            _logger.warning("No transaction found matching MoMo order id %s.", order_id)
        return tx

    def _extract_amount_data(self, payment_data):
        """Override of `payment`: MoMo sends the amount in whole dong."""
        if self.provider_code != 'momo':
            return super()._extract_amount_data(payment_data)
        amount = payment_data.get('amount')
        return {
            'amount': int(amount) if amount not in (None, '') else None,
            'currency_code': const.SUPPORTED_CURRENCY, 'precision_digits': 0,
        }

    def _momo_amount_is_short(self, payment_data):
        """`_process` calls `_apply_updates` again once the state is already `error`: check the amount here too."""
        amount = (self._extract_amount_data(payment_data) or {}).get('amount')
        return self.currency_id.compare_amounts(float(amount or 0), self.amount) != 0

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != 'momo':
            return super()._apply_updates(payment_data)

        try:
            code = int(payment_data.get('resultCode'))
        except (TypeError, ValueError):
            code = None
        if code == const.RESULT_PAID:
            if self._momo_amount_is_short(payment_data):
                return  # a wrong amount is already in `error`; only a person can settle it
            self._set_done(extra_allowed_states=('cancel',))  # money received beats a cancelled payment
        elif code in const.RESULTS_PENDING:
            self._set_pending()
        elif code in const.RESULTS_CANCELLED:
            self._set_canceled(_("Cancelled payment with code: %s", code))
        else:
            _logger.info("MoMo code %s for transaction %s.", code, self.reference)
            self._set_error(_("Received data with invalid payment status: %s.", code))

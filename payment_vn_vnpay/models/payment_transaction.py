import time
import uuid
from datetime import timedelta

import requests
from odoo import _, api, fields, models
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_vnpay import const, utils
from odoo.addons.payment_vn_vnpay.controllers.main import VnpayController
from odoo.exceptions import ValidationError
from odoo.http import request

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
        """Override of `payment` to sign the VNPay payment request the checkout form posts.

        Note: self.ensure_one() from `_get_processing_values`
        """
        if self.provider_code != 'vnpay':
            return super()._get_specific_rendering_values(processing_values)

        provider = self.provider_id
        # Saved now: it is the only key the return URL, the IPN and the cron have to find us.
        # Microsecond clock: unique per VNPay terminal even when a test and a production database share it.
        self.provider_reference = str(time.time_ns() // 1000)
        params = self._vnpay_prepare_payment_params()
        params['vnp_SecureHash'] = utils.sign(params, provider.vnpay_hash_secret)
        return {'api_url': provider._vnpay_get_payment_url(), 'params': params}

    def _vnpay_prepare_payment_params(self):
        self.ensure_one()
        provider = self.provider_id
        created = self.create_date
        lang = (self.partner_lang or '').split('_')[0]
        return {
            'vnp_Version': const.API_VERSION,
            'vnp_Command': 'pay',
            'vnp_TmnCode': provider.vnpay_tmn_code,
            'vnp_Amount': int(round(self.amount)) * 100,
            'vnp_CurrCode': const.SUPPORTED_CURRENCY,
            'vnp_TxnRef': self.provider_reference,
            'vnp_OrderInfo': utils.order_info(f"Thanh toan {self.reference}"),
            'vnp_OrderType': 'other',
            'vnp_Locale': 'vn' if lang in ('vi', '') else 'en',
            'vnp_ReturnUrl': provider.get_base_url() + VnpayController._return_url,
            'vnp_IpAddr': request.httprequest.remote_addr if request else '127.0.0.1',
            # The same date is replayed to ask VNPay about the payment (querydr), so it comes from the record.
            'vnp_CreateDate': utils.vn_date(created),
            'vnp_ExpireDate': utils.vn_date(created + timedelta(minutes=const.LINK_LIFETIME_MINUTES)),
        }

    # === REFUND === #

    def _send_refund_request(self):
        """Override of `payment` to refund the VNPay payment (`refund` command of the merchant API).

        Note: self.ensure_one() from `_refund`
        """
        if self.provider_code != 'vnpay':
            return super()._send_refund_request()

        provider = self.provider_id
        source = self.source_transaction_id
        tmn_code, secret = provider.vnpay_tmn_code, provider.vnpay_hash_secret
        amount = int(round(-self.amount))  # a refund transaction carries a negative amount
        # VNPay finds the payment by the TxnRef and the date it was created at: the same two values `querydr` uses.
        # `vnp_TransactionNo` is optional ("0" when unknown), so no extra query is needed.
        full = amount == int(round(source.amount))
        body = {
            'vnp_RequestId': uuid.uuid4().hex,
            'vnp_Version': const.API_VERSION,
            'vnp_Command': 'refund',
            'vnp_TmnCode': tmn_code,
            'vnp_TransactionType': const.REFUND_FULL if full else const.REFUND_PARTIAL,
            'vnp_TxnRef': source.provider_reference,
            'vnp_Amount': amount * 100,
            'vnp_OrderInfo': utils.order_info(f"Hoan tien {source.reference}"),
            'vnp_TransactionNo': '0',
            'vnp_TransactionDate': utils.vn_date(source.create_date),
            'vnp_CreateBy': utils.order_info(self.env.user.name) or 'odoo',
            'vnp_CreateDate': utils.vn_date(fields.Datetime.now()),
            'vnp_IpAddr': request.httprequest.remote_addr if request else '127.0.0.1',
        }
        body['vnp_SecureHash'] = utils.sign_refund_request(
            body['vnp_RequestId'], body['vnp_Version'], tmn_code, body['vnp_TransactionType'], body['vnp_TxnRef'],
            body['vnp_Amount'], body['vnp_TransactionNo'], body['vnp_TransactionDate'], body['vnp_CreateBy'],
            body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'], secret)
        # The refund has no reference of its own at VNPay but this request id: kept to find it in the VNPay portal.
        self.provider_reference = body['vnp_RequestId']
        try:
            data = provider._send_api_request('POST', '', json=body)
        except ValidationError as error:
            if not _outcome_unknown(error):
                raise
            # A refund cannot be rolled back and a second request may pay twice: never `error`, which invites a retry.
            _logger.warning("VNPay did not answer the refund of %s: %s", self.reference, error)
            self._set_pending(state_message=_(
                "VNPay did not answer the refund request: it may or may not have been made. "
                "Check it in the VNPay portal before refunding again."))
            return
        if not isinstance(data, dict) or data.get('vnp_ResponseCode') != const.RESPONSE_PAID:
            raise ValidationError(_(
                "VNPay refused the refund: %(message)s (code %(code)s)",
                message=(data or {}).get('vnp_Message'), code=(data or {}).get('vnp_ResponseCode')))
        if not utils.verify_refund_response(data, tmn_code, secret):
            # The answer says "done" but cannot be trusted: the money may have left. Not an error, not done.
            _logger.warning("VNPay refund answer of %s has an invalid signature: %s", self.reference, data)
            self._set_pending(state_message=_(
                "VNPay accepted the refund but its answer has an invalid signature: check it in the VNPay portal."))
        elif data.get('vnp_TransactionStatus') == const.REFUND_REJECTED_STATUS:
            raise ValidationError(_("VNPay rejected the refund (status %s).", const.REFUND_REJECTED_STATUS))
        else:
            self._set_done()

    # === SYNC WITH VNPAY === #

    def _vnpay_sync(self):
        """Ask VNPay for the status of the payment and process it. IPN fallback.

        :raise ValidationError: If VNPay cannot be reached or answers something unusable.
        """
        self.ensure_one()
        provider = self.provider_id
        tmn_code, secret = provider.vnpay_tmn_code, provider.vnpay_hash_secret
        body = {
            'vnp_RequestId': uuid.uuid4().hex,
            'vnp_Version': const.API_VERSION,
            'vnp_Command': 'querydr',
            'vnp_TmnCode': tmn_code,
            'vnp_TxnRef': self.provider_reference,
            'vnp_OrderInfo': utils.order_info(f"Query {self.reference}"),
            'vnp_TransactionDate': utils.vn_date(self.create_date),
            'vnp_CreateDate': utils.vn_date(fields.Datetime.now()),
            'vnp_IpAddr': '127.0.0.1',
        }
        body['vnp_SecureHash'] = utils.sign_query_request(
            body['vnp_RequestId'], body['vnp_Version'], tmn_code, body['vnp_TxnRef'],
            body['vnp_TransactionDate'], body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'],
            secret)
        data = provider._send_api_request('POST', '', json=body)
        if not isinstance(data, dict) or data.get('vnp_ResponseCode') != '00':
            # E.g. 91: the customer never reached the VNPay page. Believed without a signature: it only
            # means "nothing to process yet".
            _logger.info("VNPay querydr for %s: %s", self.reference, data)
            return
        if not utils.verify_query_response(data, tmn_code, secret):
            raise ValidationError(_("VNPay answered with an invalid signature."))
        status = data.get('vnp_TransactionStatus')
        # Same shape as a return URL / IPN, so one code path decides.
        self._record({
            'vnp_TxnRef': data['vnp_TxnRef'], 'vnp_Amount': data.get('vnp_Amount'),
            'vnp_TransactionStatus': status,
            'vnp_ResponseCode': const.RESPONSE_PAID if status == const.STATUS_PAID else '',
        })

    @api.model
    def _cron_vnpay_sync_pending(self):
        """Close what a lost IPN and an abandoned browser tab leave behind: paid but never confirmed,
        or never paid and past the payment window."""
        now = fields.Datetime.now()
        window = timedelta(minutes=const.LINK_LIFETIME_MINUTES + 5)
        txs = self.search([
            ('provider_code', '=', 'vnpay'), ('operation', '!=', 'refund'), ('state', 'in', ('draft', 'pending')),
            ('provider_reference', '!=', False),
            ('create_date', '<', now - timedelta(minutes=2)),
            ('create_date', '>', now - timedelta(days=3)),
        ], limit=100)
        for tx in txs:
            try:
                with self.env.cr.savepoint():
                    tx.with_company(tx.company_id)._vnpay_sync()
                    if tx.state in ('draft', 'pending') and tx.create_date < now - window:
                        tx.with_context(payment_safe_write=True)._set_canceled(
                            _("The payment window of VNPay elapsed."))
            except Exception:
                _logger.exception("Unable to sync VNPay transaction %s", tx.reference)

    # === PAYMENT DATA PROCESSING === #

    @api.model
    def _search_by_reference(self, provider_code, payment_data):
        """Override of `payment`: VNPay only knows our `vnp_TxnRef`, saved as `provider_reference`."""
        if provider_code != 'vnpay':
            return super()._search_by_reference(provider_code, payment_data)
        txn_ref = payment_data.get('vnp_TxnRef')
        if not txn_ref:
            _logger.warning("Received payment data from VNPay with missing vnp_TxnRef")
            return self
        tx = self.search([('provider_code', '=', 'vnpay'), ('provider_reference', '=', txn_ref)])
        if not tx:
            _logger.warning("No transaction found matching VNPay reference %s.", txn_ref)
        return tx

    def _extract_amount_data(self, payment_data):
        """Override of `payment`: VNPay sends the amount in dong x100."""
        if self.provider_code != 'vnpay':
            return super()._extract_amount_data(payment_data)
        amount = payment_data.get('vnp_Amount')
        return {
            'amount': int(amount) / 100 if amount not in (None, '') else None,
            'currency_code': const.SUPPORTED_CURRENCY, 'precision_digits': 0,
        }

    def _vnpay_amount_is_short(self, payment_data):
        """A payment again for an order already in `error` for a wrong amount must not turn it `done` for a moment."""
        amount = (self._extract_amount_data(payment_data) or {}).get('amount')
        return self.currency_id.compare_amounts(float(amount or 0), self.amount) != 0

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != 'vnpay':
            return super()._apply_updates(payment_data)

        response_code = payment_data.get('vnp_ResponseCode')
        status = payment_data.get('vnp_TransactionStatus')
        if response_code == const.RESPONSE_PAID and status in (None, const.STATUS_PAID):
            if self.state == 'error' and self._vnpay_amount_is_short(payment_data):
                return  # a wrong amount is already in `error`; only a person can settle it
            self._set_done(extra_allowed_states=('cancel',))  # money received beats a cancelled payment
        elif status == const.STATUS_PENDING or response_code == const.RESPONSE_SUSPECTED:
            self._set_pending()
        elif response_code in (*const.RESPONSE_CANCELLED, *const.RESPONSE_EXPIRED):
            self._set_canceled(_("Cancelled payment with code: %s", response_code))
        else:
            _logger.info("VNPay code %s / status %s for transaction %s.", response_code, status, self.reference)
            self._set_error(_("Received data with invalid payment status: %(code)s.", code=response_code))

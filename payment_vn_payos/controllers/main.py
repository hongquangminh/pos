import pprint

from odoo import http
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_payos import utils
from odoo.exceptions import ValidationError
from odoo.http import request
from werkzeug.exceptions import Forbidden

_logger = get_payment_logger(__name__)


class PayosController(http.Controller):
    _return_url = '/payment/payos/return'
    _webhook_url = '/payment/payos/webhook'

    @http.route(
        _return_url, type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def payos_return_from_checkout(self, **data):
        """Customer is back from PayOS (paid or cancelled). The query string is not signed, so it only
        tells us which transaction to check: the status comes from the PayOS API."""
        _logger.info("handling redirection from PayOS with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference('payos', data)
        if tx_sudo:
            try:
                tx_sudo._payos_sync()
            except ValidationError:
                _logger.warning("Unable to fetch the PayOS status of %s; relying on the webhook or cron.",
                                tx_sudo.reference)
        return request.redirect('/payment/status')

    @http.route(_webhook_url, type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def payos_webhook(self):
        """PayOS -> Odoo. The signature, checked with the checksum key of the provider that created the
        payment link, authenticates the call.

        An unknown order code is acknowledged anyway: PayOS sends a sample payload when the webhook is
        registered, and the same channel may also feed another Odoo app.
        """
        try:
            payload = request.get_json_data()
        except ValueError:  # not JSON: answered below like any non-object body
            payload = None
        _logger.info("notification received from PayOS with data:\n%s", pprint.pformat(payload))
        data = payload.get('data') if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            return request.make_json_response({'success': False}, status=400)
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference('payos', data)
        if tx_sudo:
            if not utils.verify_webhook(payload, tx_sudo.provider_id.payos_checksum_key):
                _logger.warning("Received PayOS data with invalid signature for %s.", tx_sudo.reference)
                raise Forbidden()
            if payload.get('code') == '00' and data.get('code') == '00':
                tx_sudo._process('payos', {
                    'orderCode': data['orderCode'], 'status': 'PAID',
                    'amount': data['amount'], 'amountPaid': data['amount'],
                })
        return request.make_json_response({'success': True})

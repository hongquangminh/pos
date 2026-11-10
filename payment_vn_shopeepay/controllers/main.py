import pprint

from odoo import http
from odoo.addons.payment.logging import get_payment_logger
from odoo.exceptions import ValidationError
from odoo.http import request

_logger = get_payment_logger(__name__)


class ShopeepayController(http.Controller):
    _return_url = '/payment/shopeepay/return'
    _webhook_url = '/payment/shopeepay/webhook'

    @http.route(
        _return_url, type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def shopeepay_return_from_checkout(self, **data):
        """Customer is back from ShopeePay (paid or not). The redirect is never proof of payment (ShopeePay
        says so too): the query string only tells us which transaction to check against the ShopeePay API."""
        _logger.info("handling redirection from ShopeePay with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env['payment.transaction'].sudo()._shopeepay_find(data)
        if tx_sudo:
            try:
                tx_sudo._shopeepay_sync()
            except ValidationError:
                _logger.warning("Unable to fetch the ShopeePay status of %s; relying on the callback or cron.",
                                tx_sudo.reference)
        return request.redirect('/payment/status')

    @http.route(_webhook_url, type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def shopeepay_webhook(self):
        """ShopeePay -> Odoo (callback of a checkout session).

        shortcut: ShopeePay's public docs give no payload and no signature rule for the Checkout callback, so
        the body is not trusted: it only names the payment to look at, and the result is read with a signed
        Get Checkout Status call. A forged call can cost one API request, never confirm a payment. Verify the
        signature here too once ShopeePay documents it.
        """
        try:
            payload = request.get_json_data()
        except ValueError:
            return request.make_json_response({'errcode': 1, 'debug_msg': 'invalid body'}, status=400)
        _logger.info("notification received from ShopeePay with data:\n%s", pprint.pformat(payload))
        tx_sudo = request.env['payment.transaction'].sudo()._shopeepay_find(payload)
        if tx_sudo:
            try:
                tx_sudo._shopeepay_sync()
            except ValidationError:
                # Not 0: ShopeePay resends, and the cron asks as well.
                return request.make_json_response({'errcode': -1, 'debug_msg': 'status check failed'})
        return request.make_json_response({'errcode': 0, 'debug_msg': 'success'})

import pprint

from odoo import http
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_momo import utils
from odoo.http import request

_logger = get_payment_logger(__name__)


class MomoController(http.Controller):
    _return_url = '/payment/momo/return'
    _ipn_url = '/payment/momo/ipn'

    def _process_signed(self, data):
        """The transaction of a signed MoMo message, processed. None when the message is unknown or forged:
        the signature is checked with the keys of the provider that created the payment."""
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference('momo', data)
        if not tx_sudo:
            return None, True
        provider = tx_sudo.provider_id
        if not (utils.verify_result(data, provider.momo_access_key, provider.momo_secret_key)
                and data.get('partnerCode') == provider.momo_partner_code):
            _logger.warning("Received MoMo data with invalid signature for %s.", tx_sudo.reference)
            return tx_sudo, False
        tx_sudo._process('momo', data)
        return tx_sudo, True

    @http.route(
        _return_url, type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def momo_return_from_checkout(self, **data):
        """Customer is back from MoMo (paid, cancelled or failed). The signed query string carries the
        result, so the order is confirmed even when the IPN cannot reach this server."""
        _logger.info("handling redirection from MoMo with data:\n%s", pprint.pformat(data))
        self._process_signed(data)
        return request.redirect('/payment/status')

    @http.route(_ipn_url, type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def momo_ipn(self):
        """MoMo -> Odoo, the payment result. HTTP 204 acknowledges it; anything else makes MoMo retry."""
        try:
            data = request.get_json_data()
        except ValueError:  # not JSON: answered below like any non-object body
            data = None
        _logger.info("notification received from MoMo with data:\n%s", pprint.pformat(data))
        if not isinstance(data, dict):
            return request.make_response('', status=400)
        # An unknown order is acknowledged anyway: a retry cannot make it appear.
        _tx, verified = self._process_signed(data)
        return request.make_response('', status=204 if verified else 400)

import pprint

from odoo import http
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_vnpay import const, utils
from odoo.http import request

_logger = get_payment_logger(__name__)


class VnpayController(http.Controller):
    _return_url = '/payment/vnpay/return'
    _ipn_url = '/payment/vnpay/ipn'

    @staticmethod
    def _is_authentic(tx_sudo, data):
        """Signed with the hash secret of the provider that created the payment, and about its terminal (the POS
        adapter checks the same pair): a secret shared by two terminals cannot confirm one's payment for the other."""
        provider = tx_sudo.provider_id
        return utils.verify(data, provider.vnpay_hash_secret) and data.get('vnp_TmnCode') == provider.vnpay_tmn_code

    @http.route(
        _return_url, type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def vnpay_return_from_checkout(self, **data):
        """Customer is back from VNPay (paid, cancelled or failed). The signed query string carries the
        result, so the order is confirmed even when the IPN cannot reach this server."""
        _logger.info("handling redirection from VNPay with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference('vnpay', data)
        if tx_sudo:
            if self._is_authentic(tx_sudo, data):
                tx_sudo._process('vnpay', data)
            else:
                _logger.warning("Received VNPay return data with invalid signature for %s.", tx_sudo.reference)
        return request.redirect('/payment/status')

    @http.route(_ipn_url, type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def vnpay_ipn(self, **data):
        """VNPay -> Odoo, the payment result. The answer tells VNPay whether to retry (anything but 00 does)."""
        _logger.info("notification received from VNPay with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference('vnpay', data)
        if not tx_sudo:
            return request.make_json_response(const.IPN_NOT_FOUND)
        if not self._is_authentic(tx_sudo, data):
            _logger.warning("Received VNPay IPN with invalid signature for %s.", tx_sudo.reference)
            return request.make_json_response(const.IPN_INVALID_CHECKSUM)
        if tx_sudo.state == 'done':
            return request.make_json_response(const.IPN_ALREADY_CONFIRMED)
        amount = data.get('vnp_Amount', '')
        if not amount.isdigit() or int(amount) != int(round(tx_sudo.amount)) * 100:
            _logger.warning("VNPay IPN for %s with amount %s.", tx_sudo.reference, amount)
            if amount.isdigit():
                tx_sudo._process('vnpay', data)  # puts the transaction in `error`, so the accountant can see it
            return request.make_json_response(const.IPN_INVALID_AMOUNT)
        tx_sudo._process('vnpay', data)
        return request.make_json_response(const.IPN_OK)

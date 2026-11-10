import json
import pprint

from odoo import http
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_zalopay import const, utils
from odoo.exceptions import ValidationError
from odoo.http import request

_logger = get_payment_logger(__name__)


class ZalopayController(http.Controller):
    _return_url = '/payment/zalopay/return'
    _callback_url = '/payment/zalopay/callback'

    @http.route(
        _return_url, type='http', auth='public', methods=['GET'], csrf=False, save_session=False)
    def zalopay_return_from_checkout(self, **data):
        """Customer is back from ZaloPay (paid or not). The query string carries a `checksum` (key2) that tells
        us the request is from ZaloPay; the status itself comes from the ZaloPay API."""
        _logger.info("handling redirection from ZaloPay with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference(
            'zalopay', {'app_trans_id': data.get('apptransid')})
        if tx_sudo:
            if utils.verify_redirect(data, tx_sudo.provider_id.zalopay_key2):
                try:
                    tx_sudo._zalopay_sync()
                except ValidationError:
                    _logger.warning("Unable to fetch the ZaloPay status of %s; relying on the callback or cron.",
                                    tx_sudo.reference)
            else:
                _logger.warning("Received ZaloPay return data with invalid checksum for %s.", tx_sudo.reference)
        return request.redirect('/payment/status')

    @http.route(_callback_url, type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def zalopay_callback(self):
        """ZaloPay -> Odoo, once per paid order. `mac` (HMAC-SHA256 of `data` with key2 of the provider that
        created the order) authenticates it. Anything but `return_code` 1 in the answer makes ZaloPay retry."""
        try:
            payload = json.loads(request.httprequest.get_data())
            data = json.loads(payload['data'])
            app_trans_id = data['app_trans_id']
        except (ValueError, KeyError, TypeError):
            return request.make_json_response(const.CALLBACK_INVALID, status=400)
        _logger.info("notification received from ZaloPay with data:\n%s", pprint.pformat(payload))
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference(
            'zalopay', {'app_trans_id': app_trans_id})
        if not tx_sudo:
            # Acknowledged anyway: the same app may also feed another Odoo, and a retry would not help.
            return request.make_json_response(const.CALLBACK_OK)
        provider = tx_sudo.provider_id
        if (payload.get('type', 1) not in (1, '1') or str(data.get('app_id')) != str(provider.zalopay_app_id)
                or not utils.verify_callback(payload.get('data'), payload.get('mac'), provider.zalopay_key2)):
            _logger.warning("Received ZaloPay callback with invalid signature for %s.", tx_sudo.reference)
            return request.make_json_response(const.CALLBACK_INVALID)
        tx_sudo._process('zalopay', {
            'app_trans_id': app_trans_id, 'return_code': const.RETURN_SUCCESS,
            'amount': data.get('amount'), 'zp_trans_id': data.get('zp_trans_id'),
        })
        return request.make_json_response(const.CALLBACK_OK)

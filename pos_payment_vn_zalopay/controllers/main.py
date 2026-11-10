import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

# ZaloPay retries (up to 3 times) on anything but 1; -1 is what its samples answer to a bad `mac`.
CALLBACK_OK = {'return_code': 1, 'return_message': 'success'}
CALLBACK_INVALID = {'return_code': -1, 'return_message': 'mac not equal'}


class ZalopayPosController(http.Controller):

    @http.route('/vn_pay/zalopay/<int:account_id>/callback', type='http', auth='public', methods=['POST'],
                csrf=False, save_session=False)
    def zalopay_callback(self, account_id):
        """ZaloPay -> Odoo, once per paid order. `mac` (HMAC-SHA256 of `data` with key2) authenticates it; the
        account in the URL is the one given as `callback_url` when the order was created."""
        account = request.env['vn.payment.account'].sudo().browse(account_id).exists()
        if not account or account.provider != 'zalopay':
            return request.make_response('', status=404)
        try:
            payload = json.loads(request.httprequest.get_data())
        except ValueError:
            return request.make_response('', status=400)
        result = account._zalopay_parse_callback(payload)
        if not result:
            _logger.warning("ZaloPay callback with a bad signature for account %s", account.id)
            return request.make_json_response(CALLBACK_INVALID)
        intent = request.env['vn.payment.intent'].sudo().search([
            ('account_id', '=', account.id), ('provider_ref', '=', result['provider_ref'])], limit=1)
        if intent:
            intent._mark_paid(result['txn_id'], result['amount'], payload)
        else:
            # Acknowledged anyway: the same app may also feed another Odoo, and a retry would not help.
            _logger.info("ZaloPay callback for unknown reference %s", result['provider_ref'])
        return request.make_json_response(CALLBACK_OK)

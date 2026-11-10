import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class VnPaymentController(http.Controller):

    @http.route('/vn_pay/<string:provider>/<int:account_id>/webhook',
                type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def webhook(self, provider, account_id):
        """Provider -> Odoo. The provider's signature, not the URL, is what authenticates the call."""
        account = request.env['vn.payment.account'].sudo().browse(account_id).exists()
        if not account or account.provider != provider:
            return request.make_response('', status=404)
        raw_body = request.httprequest.get_data()
        try:
            payload = json.loads(raw_body)
        except ValueError:
            return request.make_response('', status=400)
        if not isinstance(payload, dict):  # `[]` is valid JSON; every provider reads the body as an object
            return request.make_response('', status=400)
        if not account._verify_webhook(payload, request.httprequest.headers, raw_body):
            _logger.warning("VN payment webhook with a bad signature for account %s", account.id)
            return request.make_response('', status=401)

        result = account._parse_webhook(payload)
        if result:
            intent = request.env['vn.payment.intent'].sudo().search([
                ('account_id', '=', account.id), ('provider_ref', '=', result['provider_ref']),
            ], limit=1)
            if intent:
                intent._mark_paid(result['txn_id'], result['amount'], payload)
            else:
                # Still 2xx: providers send test payloads when a webhook is registered and retry on errors.
                _logger.info("VN payment webhook for unknown reference %s", result['provider_ref'])
        return request.make_response(
            json.dumps({'success': True}), headers=[('Content-Type', 'application/json')])

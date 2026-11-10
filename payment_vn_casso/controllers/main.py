import json
import pprint
from urllib.parse import urlencode

from odoo import http
from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_casso import utils
from odoo.exceptions import ValidationError
from odoo.http import request
from werkzeug.exceptions import NotFound

_logger = get_payment_logger(__name__)

# What the page does once the transaction left `pending`: the standard status page takes over.
FINAL_STATES = ('done', 'authorized', 'cancel', 'error')


class CassoController(http.Controller):
    _page_url = '/payment/casso/pay'
    _state_url = '/payment/casso/state'
    _webhook_url = '/payment/casso/webhook'

    def _get_tx(self, tx_id, access_token):
        tx_sudo = request.env['payment.transaction'].sudo().browse(tx_id).exists()
        if not tx_sudo or tx_sudo.provider_code != 'casso' or not payment_utils.check_access_token(
                access_token, tx_sudo.id, tx_sudo.reference, tx_sudo.amount):
            raise NotFound()
        return tx_sudo

    @http.route(f'{_page_url}/<int:tx_id>/<string:access_token>', type='http', auth='public', website=True,
                sitemap=False)
    def casso_pay_page(self, tx_id, access_token):
        """The QR, the bank details and the memo. The page polls the state and hands over to the standard
        payment status page when the transaction is no longer pending."""
        tx_sudo = self._get_tx(tx_id, access_token)
        if tx_sudo.state != 'pending':
            return request.redirect('/payment/status')
        provider = tx_sudo.provider_id
        return request.render('payment_vn_casso.pay_page', {
            'tx': tx_sudo,
            'provider': provider,
            'bank_name': provider.casso_bank_id.name,
            'memo': tx_sudo._casso_get_memo(),
            'qr_url': '/report/barcode/?' + urlencode({
                'barcode_type': 'QR', 'value': tx_sudo._casso_get_qr_payload(), 'width': 300, 'height': 300}),
            'state_url': f'{self._state_url}/{tx_sudo.id}/{access_token}',
        })

    @http.route(f'{_state_url}/<int:tx_id>/<string:access_token>', type='http', auth='public', website=True,
                sitemap=False)
    def casso_state(self, tx_id, access_token, check=None):
        """State of the transaction for the polling page. `check` also asks Casso (needs an API key)."""
        tx_sudo = self._get_tx(tx_id, access_token)
        if check and tx_sudo.state == 'pending':
            try:
                tx_sudo._casso_sync()
            except ValidationError:
                _logger.warning("Unable to fetch the Casso transfers for %s.", tx_sudo.reference)
        return request.make_json_response({'state': tx_sudo.state, 'final': tx_sudo.state in FINAL_STATES})

    @http.route(f'{_webhook_url}/<int:provider_id>', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def casso_webhook(self, provider_id):
        """Casso -> Odoo (Webhook V2), on every money movement of the linked bank accounts. The signature
        of the body authenticates the call.

        Whatever is not ours (another account, an outgoing transfer, a memo without our code, the "Gọi thử"
        test payload) is acknowledged anyway: Casso retries on errors and pauses the integration after 17 of them.
        """
        provider_sudo = request.env['payment.provider'].sudo().browse(provider_id).exists()
        if not provider_sudo or provider_sudo.code != 'casso':
            raise NotFound()
        try:
            payload = json.loads(request.httprequest.get_data())
        except ValueError:
            return request.make_json_response({'success': False}, status=400)
        if not provider_sudo._casso_verify_webhook(request.httprequest.headers, payload):
            _logger.warning("Received Casso data with a bad signature for provider %s.", provider_sudo.id)
            # TEMPORARY DIAGNOSTIC (do not merge): say which serialisation of the body matches the key.
            import hashlib
            import hmac
            raw = request.httprequest.get_data(as_text=True)
            header = request.httprequest.headers.get('X-Casso-Signature') or ''
            parts = dict(p.split('=', 1) for p in header.split(',') if '=' in p)
            key = (provider_sudo.casso_webhook_secret or '').encode()
            variants = {
                'sorted': json.dumps(utils._sort_keys(payload), separators=(',', ':'), ensure_ascii=False),
                'sorted_ascii': json.dumps(utils._sort_keys(payload), separators=(',', ':')),
                'unsorted': json.dumps(payload, separators=(',', ':'), ensure_ascii=False),
                'raw': raw,
            }
            match = [
                name for name, text in variants.items()
                if hmac.new(key, f"{parts.get('t', '')}.{text}".encode(), hashlib.sha512).hexdigest()
                == parts.get('v1', '').strip().lower()
            ]
            return request.make_json_response({
                'diag': True, 'key_set': bool(key), 'key_len': len(key), 'header': header[:20] + '...',
                'has_t': 't' in parts, 'v1_len': len(parts.get('v1', '')), 'match': match, 'body': raw[:1500],
            }, status=403)
        _logger.info("notification received from Casso with data:\n%s", pprint.pformat(payload))
        transfer = payload.get('data')
        if payload.get('error') == 0 and isinstance(transfer, dict) and transfer.get('id') \
                and provider_sudo._casso_match(transfer.get('accountNumber'), transfer.get('virtualAccountNumber')):
            code = utils.find_code(provider_sudo.casso_code_prefix, transfer.get('description'))
            amount = int(round(float(transfer.get('amount') or 0)))
            tx_sudo = amount > 0 and code and request.env['payment.transaction'].sudo()._search_by_reference(
                'casso', {'code': code, 'provider_id': provider_sudo.id})
            if tx_sudo:
                tx_sudo._process('casso', {'code': code, 'amount': amount})
        return request.make_json_response({'success': True})

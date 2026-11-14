import pprint
from urllib.parse import urlencode

from odoo import _, http
from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_sepay import utils
from odoo.exceptions import ValidationError
from odoo.http import request
from werkzeug.exceptions import Forbidden, NotFound

_logger = get_payment_logger(__name__)

# What the page does once the transaction left `pending`: the standard status page takes over.
FINAL_STATES = ('done', 'authorized', 'cancel', 'error')


class SepayController(http.Controller):
    _page_url = '/payment/sepay/pay'
    _state_url = '/payment/sepay/state'
    _webhook_url = '/payment/sepay/webhook'

    def _get_tx(self, tx_id, access_token):
        tx_sudo = request.env['payment.transaction'].sudo().browse(tx_id).exists()
        if not tx_sudo or tx_sudo.provider_code != 'sepay' or not payment_utils.check_access_token(
                access_token, tx_sudo.id, tx_sudo.reference, tx_sudo.amount):
            raise NotFound()
        return tx_sudo

    @http.route(f'{_page_url}/<int:tx_id>/<string:access_token>', type='http', auth='public', website=True,
                sitemap=False)
    def sepay_pay_page(self, tx_id, access_token):
        """The QR, the bank details and the memo. The page polls the state and hands over to the standard
        payment status page when the transaction is no longer pending."""
        tx_sudo = self._get_tx(tx_id, access_token)
        if tx_sudo.state != 'pending':
            return request.redirect('/payment/status')
        provider = tx_sudo.provider_id
        return request.render('payment_vn_sepay.pay_page', {
            'tx': tx_sudo,
            'provider': provider,
            'bank_name': provider.sepay_bank_id.name,
            'memo': tx_sudo._sepay_get_memo(),
            'qr_url': '/report/barcode/?' + urlencode({
                'barcode_type': 'QR', 'value': tx_sudo._sepay_get_qr_payload(), 'width': 300, 'height': 300}),
            'state_url': f'{self._state_url}/{tx_sudo.id}/{access_token}',
        })

    @http.route(f'{_state_url}/<int:tx_id>/<string:access_token>', type='http', auth='public', website=True,
                sitemap=False)
    def sepay_state(self, tx_id, access_token, check=None):
        """State of the transaction for the polling page. `check` also asks SePay (needs an API token)."""
        tx_sudo = self._get_tx(tx_id, access_token)
        if check and tx_sudo.state == 'pending':
            try:
                tx_sudo._sepay_sync_throttled()
            except ValidationError:
                _logger.warning("Unable to fetch the SePay transfers for %s.", tx_sudo.reference)
        if tx_sudo.payment_data_ids:  # the data a webhook or the check just recorded: do not wait for the cron
            request.env['payment.transaction']._run_processing()
            tx_sudo.invalidate_recordset(['state'])
        return request.make_json_response({'state': tx_sudo.state, 'final': tx_sudo.state in FINAL_STATES})

    @http.route(f'{_webhook_url}/<int:provider_id>', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def sepay_webhook(self, provider_id):
        """SePay -> Odoo, on every money movement of the company's bank accounts. The API key SePay sends
        back authenticates the call.

        Whatever is not ours (another account, an outgoing transfer, a memo without our code, a test
        payload) is acknowledged anyway: SePay retries on errors, and the same webhook may be shared.
        """
        provider_sudo = request.env['payment.provider'].sudo().browse(provider_id).exists()
        if not provider_sudo or provider_sudo.code != 'sepay':
            raise NotFound()
        if not provider_sudo._sepay_verify_webhook(request.httprequest.headers):
            _logger.warning("Received SePay data with a bad API key for provider %s.", provider_sudo.id)
            raise Forbidden()
        try:
            payload = request.get_json_data()
        except ValueError:  # not JSON: answered below like any non-object body
            payload = None
        _logger.info("notification received from SePay with data:\n%s", pprint.pformat(payload))
        if not isinstance(payload, dict):
            return request.make_json_response({'success': False}, status=400)
        if payload.get('transferType') == 'in' and payload.get('id') \
                and provider_sudo._sepay_match(payload.get('subAccount'), payload.get('accountNumber')):
            codes = utils.find_codes(provider_sudo.sepay_code_prefix, payload.get('code'), payload.get('content'))
            for code in codes:
                tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference(
                    'sepay', {'code': code, 'provider_id': provider_sudo.id})
                if tx_sudo:
                    amount = int(round(float(payload.get('transferAmount') or 0)))
                    txn_id = str(payload['id'])
                    if tx_sudo.state != 'done':
                        tx_sudo.with_context(payment_safe_write=True).sepay_txn_id = txn_id
                        tx_sudo._record({'code': code, 'amount': amount})
                    elif not tx_sudo.sepay_txn_id:
                        # Confirmed by the polling fallback, whose transfers carry other ids: this webhook names that
                        # transfer. shortcut: a second transfer whose webhook comes first is taken for it, as is the
                        # first webhook of a payment confirmed before this field existed; compare amounts and times if
                        # that happens.
                        tx_sudo.with_context(payment_safe_write=True).sepay_txn_id = txn_id
                    elif tx_sudo.sepay_txn_id != txn_id:
                        tx_sudo._log_message_on_linked_documents(_(
                            "SePay reports a second transfer of %(amount)s with the code %(code)s (bank transaction "
                            "%(id)s) for a payment already confirmed by bank transaction %(first)s: the customer paid "
                            "twice.", amount=amount, code=code, id=txn_id, first=tx_sudo.sepay_txn_id))
                    # Else a replay of the confirming webhook: nothing to do.
                    break
        return request.make_json_response({'success': True})

import logging

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

_logger = logging.getLogger(__name__)


class ShopeepayPosController(http.Controller):

    @http.route('/vn_pay/shopeepay/<int:account_id>/webhook', type='http', auth='public', methods=['POST'],
                csrf=False, save_session=False)
    def shopeepay_webhook(self, account_id):
        """ShopeePay -> Odoo (Notify Transaction Status).

        shortcut: ShopeePay's public docs name neither the signature header nor the string to sign, so the
        notification is not trusted: it only says which payment to look at, and the result is read with a
        signed Check Transaction Status call. A forged call can cost one API request, never mark a payment as
        paid. Verify the signature here too once ShopeePay documents it.
        """
        account = request.env['vn.payment.account'].sudo().browse(account_id).exists()
        if not account or account.provider != 'shopeepay':
            return request.make_response('', status=404)
        try:
            payload = request.get_json_data()
        except ValueError:
            return request.make_json_response({'errcode': 1, 'debug_msg': 'invalid body'}, status=400)
        reference = payload.get('payment_reference_id') if isinstance(payload, dict) else None
        intent = request.env['vn.payment.intent'].sudo().search([
            ('account_id', '=', account.id), ('provider_ref', '=', reference)], limit=1) if reference else None
        if intent and intent.state != 'paid':
            try:
                intent._apply_query()
            except UserError:
                # Not 0: ShopeePay resends (twice, 5 minutes apart) and the cron asks as well.
                _logger.warning("ShopeePay notification for %s: status check failed", reference)
                return request.make_json_response({'errcode': -1, 'debug_msg': 'status check failed'})
        elif not intent:
            _logger.info("ShopeePay notification for unknown reference %s", reference)
        return request.make_json_response({'errcode': 0, 'debug_msg': 'success'})

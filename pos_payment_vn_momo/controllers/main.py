import logging

from odoo import http
from odoo.addons.pos_payment_vn_base.controllers.main import VnCustomerPageMixin
from odoo.http import request

from .. import utils
from ..models.vn_payment_account import RESULT_CANCELLED, RESULT_PAID

_logger = logging.getLogger(__name__)


class MomoPosController(VnCustomerPageMixin, http.Controller):

    def _find_intent(self, account_id, data):
        """The intent of a signed MoMo message, or None. The signature is checked with the secret of the
        account in the URL: nothing else can authenticate the call."""
        account = request.env['vn.payment.account'].sudo().browse(account_id).exists()
        if not account or account.provider != 'momo':
            return None, False
        intent = request.env['vn.payment.intent']._find_by_ref(account, data.get('orderId'))
        if not intent:
            return None, False
        verified = (utils.verify_result(data, account.momo_access_key, account.momo_secret_key)
                    and data.get('partnerCode') == account.momo_partner_code)
        return intent, verified

    def _apply(self, intent, data):
        """Record a signed MoMo result."""
        try:
            code = int(data.get('resultCode'))
        except (TypeError, ValueError):
            return
        if code == RESULT_PAID:
            try:
                amount = int(data.get('amount'))
            except (TypeError, ValueError):
                amount = 0
            intent._mark_paid(str(data.get('transId')), amount, dict(data))
        elif code in RESULT_CANCELLED:
            # Cancelled, expired or refused (by the customer, the issuer or the account): the cashier gets a new QR.
            intent._close('cancelled')
        # Anything else (1000 initiated, 7000 processing...) stays pending: the cron and the cashier's check ask MoMo.

    @http.route('/vn_pay/momo/<int:account_id>/ipn', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def momo_ipn(self, account_id):
        """MoMo -> Odoo. HTTP 204 acknowledges; anything else makes MoMo retry."""
        try:
            data = request.get_json_data()
        except ValueError:  # not JSON: answered below like any non-object body
            data = None
        if not isinstance(data, dict):
            return request.make_response('', status=400)
        intent, verified = self._find_intent(account_id, data)
        if not intent:
            # Acknowledged anyway: a retry cannot make an unknown order appear.
            _logger.info("MoMo IPN for an unknown order %s", data.get('orderId'))
            return request.make_response('', status=204)
        if not verified:
            _logger.warning("MoMo IPN with a bad signature for %s", data.get('orderId'))
            return request.make_response('', status=400)
        self._apply(intent, data)
        return request.make_response('', status=204)

    @http.route('/vn_pay/momo/<int:account_id>/return', type='http', auth='public', methods=['GET'], csrf=False,
                save_session=False)
    def momo_return(self, account_id, **data):
        """The customer's phone is back from MoMo. The signed result is applied like an IPN (it also covers
        an IPN that cannot reach us); the page only tells the customer to hand back to the cashier."""
        intent, verified = self._find_intent(account_id, data)
        if intent and verified:
            self._apply(intent, data)
            if data.get('resultCode') == '0':
                return self._return_page(paid=True)
        return self._return_page(paid=False)

from unittest.mock import patch

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_momo import const, utils
from odoo.addons.payment_vn_momo.controllers.main import MomoController
from odoo.addons.payment_vn_momo.tests.common import ACCESS_KEY, PARTNER_CODE, SECRET_KEY, MomoCommon
from odoo.exceptions import ValidationError
from odoo.fields import Datetime
from odoo.tests import tagged
from odoo.tools import mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
PAYMENT_TX = 'odoo.addons.payment.models.payment_transaction'
MOMO_TX = 'odoo.addons.payment_vn_momo.models.payment_transaction'
MOMO_CTRL = 'odoo.addons.payment_vn_momo.controllers.main'
PAY_URL = 'https://test-payment.momo.vn/v2/gateway/pay?t=1'


@tagged('post_install', '-at_install')
class MomoTest(MomoCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.momo._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._get_compatible_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.momo in providers, expected, currency.name)

    def test_api_url_follows_the_provider_state_unless_overridden(self):
        self.momo.state = 'test'
        self.assertEqual(self.momo._build_request_url(const.CREATE_ENDPOINT),
                         'https://test-payment.momo.vn/v2/gateway/api/create')
        self.momo.state = 'enabled'
        self.assertEqual(self.momo._build_request_url(const.QUERY_ENDPOINT),
                         'https://payment.momo.vn/v2/gateway/api/query')
        self.momo.momo_api_url = 'https://example.test'
        self.assertEqual(self.momo._momo_get_api_url(), 'https://example.test')

    # --- payment request ------------------------------------------------------

    def _created(self, **values):
        return {'resultCode': 0, 'message': 'Successful.', 'payUrl': PAY_URL, **values}

    def test_rendering_values_send_a_signed_request_and_keep_the_order_id(self):
        tx = self._create_transaction('redirect', reference='INV/2026/00001')
        with patch(SEND, return_value=self._created()) as send:
            values = tx._get_specific_rendering_values({})
        method, endpoint = send.call_args.args
        body = send.call_args.kwargs['json']
        self.assertEqual((method, endpoint), ('POST', const.CREATE_ENDPOINT))
        self.assertEqual(values, {'api_url': PAY_URL})
        self.assertEqual(tx.provider_reference, body['orderId'])
        self.assertEqual(
            (body['amount'], body['partnerCode'], body['requestType']), ('20000', PARTNER_CODE, 'captureWallet'))
        self.assertEqual(body['orderInfo'], 'Thanh toan INV/2026/00001')
        self.assertTrue(body['redirectUrl'].endswith(MomoController._return_url))
        self.assertTrue(body['ipnUrl'].endswith(MomoController._ipn_url))
        self.assertEqual(body['signature'], utils.sign_create(body, ACCESS_KEY, SECRET_KEY))

    def test_redirect_form_is_a_get_form_to_the_momo_page(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value=self._created()):
            html = tx._get_processing_values()['redirect_form_html']
        self.assertIn('method="get"', html)
        self.assertIn(f'action="{PAY_URL}"', html)

    @mute_logger(PAYMENT_TX)
    def test_momo_refusing_the_payment_is_an_error_on_the_transaction(self):
        for answer in ({'resultCode': 11, 'message': 'Access denied'}, {'resultCode': 0, 'message': 'no url'}):
            tx = self._create_transaction('redirect', reference=f"E{answer['resultCode']}")
            with patch(SEND, return_value=answer):
                self.assertEqual(tx._get_specific_rendering_values({}), {})
            self.assertEqual(tx.state, 'error')

    # --- return from checkout -------------------------------------------------

    def _open(self, url, params):
        return self.url_open(self._build_url(url), params=params)

    def _query_string(self, **kwargs):
        return {k: str(v) for k, v in self._result(**kwargs).items()}

    def test_return_with_a_good_signature_confirms(self):
        tx = self._create_momo_tx()
        response = self._open(MomoController._return_url, self._query_string())
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(tx.state, 'done')

    @mute_logger(MOMO_CTRL)
    def test_return_with_a_bad_signature_changes_nothing(self):
        tx = self._create_momo_tx()
        data = self._query_string()
        data['amount'] = '100'
        self._open(MomoController._return_url, data)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(MOMO_CTRL)
    def test_return_cannot_fail_a_transaction_without_the_keys(self):
        tx = self._create_momo_tx()
        self._open(MomoController._return_url, {'orderId': self.order_id, 'resultCode': '1006'})
        self.assertEqual(tx.state, 'draft')

    def test_customer_refusal_and_expiry_cancel_the_transaction(self):
        for code in (1005, 1006):
            tx = self._create_momo_tx(reference=f'c{code}')
            tx._process('momo', self._result(code=code))
            self.assertEqual(tx.state, 'cancel', code)

    @mute_logger(PAYMENT_TX, MOMO_TX)
    def test_a_failed_payment_is_an_error(self):
        tx = self._create_momo_tx()
        tx._process('momo', self._result(code=1001))
        self.assertEqual(tx.state, 'error')

    @mute_logger(PAYMENT_TX)
    def test_wrong_amount_is_an_error_not_a_payment(self):
        tx = self._create_momo_tx()
        tx._process('momo', self._result(amount=1000))
        tx._process('momo', self._result(amount=1000))
        self.assertEqual(tx.state, 'error')

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_momo_tx()
        tx._set_canceled()
        tx._process('momo', self._result())
        self.assertEqual(tx.state, 'done')

    def test_payment_in_progress_stays_pending(self):
        tx = self._create_momo_tx()
        tx._process('momo', self._result(code=7000))
        self.assertEqual(tx.state, 'pending')

    # --- IPN ------------------------------------------------------------------

    def _ipn(self, data):
        return self.url_open(self._build_url(MomoController._ipn_url), json=data)

    def test_ipn_confirms_and_acknowledges_with_204(self):
        tx = self._create_momo_tx()
        self.assertEqual(self._ipn(self._result()).status_code, 204)
        self.assertEqual(tx.state, 'done')

    def test_ipn_replay_changes_nothing(self):
        tx = self._create_momo_tx()
        data = self._result()
        self._ipn(data)
        self.assertEqual(self._ipn(data).status_code, 204)
        self.assertEqual(tx.state, 'done')

    @mute_logger(MOMO_CTRL)
    def test_ipn_with_a_bad_signature_is_refused(self):
        tx = self._create_momo_tx()
        self.assertEqual(self._ipn({**self._result(), 'amount': 100}).status_code, 400)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(MOMO_CTRL)
    def test_ipn_signed_for_another_partner_is_refused(self):
        tx = self._create_momo_tx()
        data = {**self._result(), 'partnerCode': 'OTHER'}
        data['signature'] = utils.sign_result(data, ACCESS_KEY, SECRET_KEY)
        self.assertEqual(self._ipn(data).status_code, 400)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(PAYMENT_TX)
    def test_ipn_for_an_unknown_order_is_acknowledged(self):
        self.assertEqual(self._ipn(self._result(orderId='42')).status_code, 204)

    def test_ipn_that_is_not_a_json_object_is_refused(self):
        response = self.url_open(self._build_url(MomoController._ipn_url), data='[1]',
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 400)

    @mute_logger(PAYMENT_TX)
    def test_ipn_with_another_amount_is_an_error_not_a_payment(self):
        tx = self._create_momo_tx()
        self.assertEqual(self._ipn(self._result(amount=1000)).status_code, 204)
        self.assertEqual(tx.state, 'error')

    def test_ipn_of_a_cancelled_payment_is_acknowledged(self):
        tx = self._create_momo_tx()
        self.assertEqual(self._ipn(self._result(code=1006)).status_code, 204)
        self.assertEqual(tx.state, 'cancel')

    def test_routes_do_not_open_a_session(self):
        for route in (MomoController.momo_return_from_checkout, MomoController.momo_ipn):
            self.assertIs(route.original_routing['save_session'], False)

    # --- query ----------------------------------------------------------------

    def test_sync_sends_a_signed_query_and_confirms(self):
        tx = self._create_momo_tx()
        with patch(SEND, return_value={'resultCode': 0, 'amount': 20000, 'transId': 4088878653}) as send:
            tx._momo_sync()
        self.assertEqual(send.call_args.args, ('POST', const.QUERY_ENDPOINT))
        body = send.call_args.kwargs['json']
        self.assertEqual(body['orderId'], self.order_id)
        self.assertEqual(body['signature'], utils.sign_query(body, ACCESS_KEY, SECRET_KEY))
        self.assertEqual(tx.state, 'done')

    def test_sync_in_progress_is_pending_and_expired_is_cancelled(self):
        for code, state in ((1000, 'pending'), (1005, 'cancel')):
            tx = self._create_momo_tx(reference=f's{code}')
            with patch(SEND, return_value={'resultCode': code, 'amount': 20000}):
                tx._momo_sync()
            self.assertEqual(tx.state, state, code)

    def test_sync_of_an_unknown_result_changes_nothing(self):
        tx = self._create_momo_tx()
        with patch(SEND, return_value={'resultCode': 42, 'message': 'Order not found'}):
            tx._momo_sync()
        self.assertEqual(tx.state, 'draft')

    def test_sync_refuses_an_unusable_answer(self):
        tx = self._create_momo_tx()
        with patch(SEND, return_value={'message': 'oops'}), self.assertRaises(ValidationError):
            tx._momo_sync()

    # --- cron -----------------------------------------------------------------

    def _age(self, txs, minutes):
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id IN %s",
            (Datetime.subtract(Datetime.now(), minutes=minutes), tuple(txs.ids)))
        self.env.invalidate_all()

    def test_cron_syncs_cancels_and_survives_failures(self):
        paid, young, broken, abandoned = (
            self._create_momo_tx(reference=ref) for ref in ('paid', 'young', 'broken', 'abandoned'))
        paid.provider_reference, broken.provider_reference, abandoned.provider_reference = '1', '2', '3'
        self._age(paid | broken, 10)
        self._age(abandoned, 120)

        def send(self_, method, endpoint, json=None, **kwargs):
            order_id = json['orderId']
            if order_id == '2':
                raise ValidationError("down")
            if order_id == '3':
                return {'resultCode': 42}
            return {'resultCode': 0, 'amount': 20000, 'transId': 1}

        with patch(SEND, autospec=True, side_effect=send), mute_logger(MOMO_TX):
            self.env['payment.transaction']._cron_momo_sync_pending()
        self.assertEqual(paid.state, 'done')
        self.assertEqual(broken.state, 'draft')
        self.assertEqual(young.state, 'draft')
        self.assertEqual(abandoned.state, 'cancel')

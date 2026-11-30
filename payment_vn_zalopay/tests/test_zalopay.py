import json
from unittest.mock import patch

import requests
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_zalopay import const, utils
from odoo.addons.payment_vn_zalopay.controllers.main import ZalopayController
from odoo.addons.payment_vn_zalopay.tests.common import APP_ID, KEY1, ZalopayCommon
from odoo.exceptions import ValidationError
from odoo.fields import Datetime
from odoo.tests import tagged
from odoo.tools import mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
PAYMENT_TX = 'odoo.addons.payment.models.payment_transaction'
ZALOPAY_TX = 'odoo.addons.payment_vn_zalopay.models.payment_transaction'
ZALOPAY_CTRL = 'odoo.addons.payment_vn_zalopay.controllers.main'
ORDER_URL = 'https://qcgateway.zalopay.vn/openinapp?order=abc'

REQUEST = 'odoo.addons.payment.models.payment_provider.requests.request'
CORE_PROVIDER = 'odoo.addons.payment.models.payment_provider'  # logs every HTTP error as ERROR


def http_response(status, body=None):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body or {}).encode()
    response.headers['Content-Type'] = 'application/json'
    return response


@tagged('post_install', '-at_install')
class ZalopayTest(ZalopayCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.zalopay._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._find_available_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.zalopay in providers, expected, currency.name)

    def test_api_url_follows_the_provider_state_unless_overridden(self):
        self.zalopay.is_live = False
        self.assertEqual(self.zalopay._zalopay_get_api_url(), const.SANDBOX_API_URL)
        self.assertEqual(self.zalopay._build_request_url('/v2/create'), const.SANDBOX_API_URL + '/v2/create')
        self.zalopay.is_live = True
        self.assertEqual(self.zalopay._zalopay_get_api_url(), const.PRODUCTION_API_URL)
        self.zalopay.zalopay_api_url = 'https://example.test/'
        self.assertEqual(self.zalopay._zalopay_get_api_url(), 'https://example.test')

    def test_callback_url_is_shown_on_the_provider(self):
        self.assertTrue(self.zalopay.zalopay_callback_url.endswith(ZalopayController._callback_url))

    # --- order creation -------------------------------------------------------

    def test_rendering_values_send_a_signed_order_and_redirect_to_the_gateway(self):
        tx = self._create_transaction('redirect', reference='INV/2026/00001')
        answer = {'return_code': 1, 'order_url': ORDER_URL, 'zp_trans_token': 't'}
        with patch(SEND, return_value=answer) as send:
            values = tx._get_specific_rendering_values({})
        self.assertEqual(values, {'api_url': 'https://qcgateway.zalopay.vn/openinapp', 'params': {'order': 'abc'}})
        order = send.call_args.kwargs['data']
        self.assertEqual(send.call_args.args[:2], ('POST', '/v2/create'))
        self.assertEqual(tx.provider_reference, order['app_trans_id'])
        self.assertRegex(order['app_trans_id'], r'^\d{6}_\d{16}$')
        self.assertEqual(order['app_trans_id'][:6], utils.vn_day(Datetime.now()))
        self.assertEqual((order['app_id'], order['amount']), (APP_ID, 20000))
        self.assertEqual(order['mac'], utils.sign_create(
            APP_ID, order['app_trans_id'], order['app_user'], 20000, order['app_time'], order['embed_data'],
            order['item'], KEY1))
        embed = json.loads(order['embed_data'])
        self.assertTrue(embed['redirecturl'].endswith(ZalopayController._return_url))
        self.assertNotIn('?', embed['redirecturl'])  # ZaloPay appends its own query string
        self.assertTrue(order['callback_url'].endswith(ZalopayController._callback_url))
        self.assertIn('INV/2026/00001', order['description'])

    @mute_logger(PAYMENT_TX)
    def test_order_refused_or_unreachable_is_an_error_not_a_crash(self):
        refused = {'return_code': 2, 'sub_return_code': -402, 'sub_return_message': 'Chu ky khong hop le'}
        for ref, effect in (('refused', {'return_value': refused}), ('down', {'side_effect': ValidationError('down')})):
            tx = self._create_transaction('redirect', reference=ref)
            with patch(SEND, **effect):
                self.assertEqual(tx._get_specific_rendering_values({}), {})
            self.assertEqual(tx.state, 'error')

    def test_redirect_form_goes_to_the_order_url(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value={'return_code': 1, 'order_url': ORDER_URL}):
            html = tx._get_processing_values()['redirect_form_html']
        self.assertIn('method="get"', html)
        self.assertIn('action="https://qcgateway.zalopay.vn/openinapp"', html)
        self.assertIn('name="order"', html)
        self.assertIn('value="abc"', html)

    # --- return from checkout -------------------------------------------------

    def _open(self, url, params):
        return self.url_open(self._build_url(url), params=params)

    def test_return_with_a_good_checksum_asks_zalopay_and_confirms(self):
        tx = self._create_zalopay_tx()
        with patch(SEND, return_value=self._query_answer()) as send:
            response = self._open(ZalopayController._return_url, self._redirect_params())
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(send.call_args.args[:2], ('POST', '/v2/query'))
        self.assertEqual(tx.state, 'done')

    @mute_logger(ZALOPAY_CTRL)
    def test_return_with_a_bad_checksum_asks_nothing(self):
        tx = self._create_zalopay_tx()
        with patch(SEND) as send:
            self._open(ZalopayController._return_url, self._redirect_params(key2='wrong'))
            self._open(ZalopayController._return_url, {'apptransid': self.app_trans_id, 'status': '1'})
        send.assert_not_called()
        self.assertEqual(tx.state, 'draft')

    @mute_logger(ZALOPAY_CTRL)
    def test_return_survives_zalopay_being_down(self):
        tx = self._create_zalopay_tx()
        with patch(SEND, side_effect=ValidationError('down')):
            response = self._open(ZalopayController._return_url, self._redirect_params())
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(tx.state, 'draft')

    # --- callback -------------------------------------------------------------

    def _callback(self, body):
        response = self.url_open(
            self._build_url(ZalopayController._callback_url), data=json.dumps(body),
            headers={'Content-Type': 'application/json'})
        return response.status_code, response.json()

    def test_callback_confirms_and_a_replay_is_acknowledged(self):
        tx = self._create_zalopay_tx()
        for _i in range(2):
            self.assertEqual(self._callback(self._callback_body()), (200, const.CALLBACK_OK))
        self.assertEqual(tx.state, 'done')

    @mute_logger(ZALOPAY_CTRL)
    def test_callback_with_a_bad_mac_is_refused(self):
        tx = self._create_zalopay_tx()
        self.assertEqual(self._callback(self._callback_body(key2='wrong')), (200, const.CALLBACK_INVALID))
        body = self._callback_body()
        body['data'] = body['data'].replace('20000', '1')
        self.assertEqual(self._callback(body), (200, const.CALLBACK_INVALID))
        self.assertEqual(tx.state, 'draft')

    @mute_logger(ZALOPAY_CTRL)
    def test_callback_of_another_app_or_type_is_refused(self):
        tx = self._create_zalopay_tx()
        self.assertEqual(self._callback(self._callback_body(app_id=1))[1], const.CALLBACK_INVALID)
        self.assertEqual(self._callback({**self._callback_body(), 'type': 2})[1], const.CALLBACK_INVALID)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(PAYMENT_TX)
    def test_callback_with_another_amount_is_an_error_not_a_payment(self):
        tx = self._create_zalopay_tx()
        self._callback(self._callback_body(amount=1000))
        self._callback(self._callback_body(amount=1000))
        self.assertEqual(tx.state, 'error')

    @mute_logger(PAYMENT_TX)
    def test_callback_for_an_unknown_order_is_acknowledged(self):
        self.assertEqual(self._callback(self._callback_body(app_trans_id='261110_1'))[1], const.CALLBACK_OK)

    def test_callback_junk_is_a_400(self):
        response = self.url_open(self._build_url(ZalopayController._callback_url), data='not json',
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 400)

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_zalopay_tx()
        tx._set_canceled()
        self._callback(self._callback_body())
        self.assertEqual(tx.state, 'done')

    def test_routes_do_not_open_a_session(self):
        for route in (ZalopayController.zalopay_return_from_checkout, ZalopayController.zalopay_callback):
            self.assertIs(route.original_routing['save_session'], False)

    # --- query ----------------------------------------------------------------

    def test_sync_sends_a_signed_query_and_confirms(self):
        tx = self._create_zalopay_tx()
        with patch(SEND, return_value=self._query_answer()) as send:
            tx._zalopay_sync()
            self._run_processing()
        self.assertEqual(send.call_args.kwargs['data'], {
            'app_id': APP_ID, 'app_trans_id': self.app_trans_id,
            'mac': utils.sign_query(APP_ID, self.app_trans_id, KEY1)})
        self.assertEqual(tx.state, 'done')

    def test_sync_processing_or_failed_is_pending_not_cancelled(self):
        for code in (3, 2):
            tx = self._create_zalopay_tx(reference=f'p{code}')
            with patch(SEND, return_value=self._query_answer(return_code=code)):
                tx._zalopay_sync()
                self._run_processing()
            self.assertEqual(tx.state, 'pending', code)

    def test_sync_refuses_an_unexpected_answer(self):
        tx = self._create_zalopay_tx()
        with patch(SEND, return_value={'foo': 'bar'}), self.assertRaises(ValidationError):
            tx._zalopay_sync()
            self._run_processing()

    @mute_logger(PAYMENT_TX)
    def test_sync_with_another_amount_is_an_error(self):
        tx = self._create_zalopay_tx()
        with patch(SEND, return_value=self._query_answer(amount=1000)):
            tx._zalopay_sync()
            self._run_processing()
        self.assertEqual(tx.state, 'error')

    # --- cron -----------------------------------------------------------------

    def _age(self, txs, minutes):
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id IN %s",
            (Datetime.subtract(Datetime.now(), minutes=minutes), tuple(txs.ids)))
        self.env.invalidate_all()

    def test_cron_syncs_cancels_and_survives_failures(self):
        paid, young, broken, abandoned = (
            self._create_zalopay_tx(reference=ref) for ref in ('paid', 'young', 'broken', 'abandoned'))
        paid.provider_reference, broken.provider_reference, abandoned.provider_reference = '1', '2', '3'
        self._age(paid | broken, 10)
        self._age(abandoned, 60)

        def send(self_, method, endpoint, data=None, **kwargs):
            ref = data['app_trans_id']
            if ref == '2':
                raise ValidationError("down")
            if ref == '3':
                return self._query_answer(return_code=3)
            return self._query_answer()

        with patch(SEND, autospec=True, side_effect=send), mute_logger(ZALOPAY_TX):
            self.env['payment.transaction']._cron_zalopay_sync_pending()
        self._run_processing()
        self.assertEqual(paid.state, 'done')
        self.assertEqual(broken.state, 'draft')
        self.assertEqual(young.state, 'draft')
        self.assertEqual(abandoned.state, 'cancel')

    # --- refund ---------------------------------------------------------------

    def _paid_source(self):
        tx = self._create_zalopay_tx()
        tx._set_done()
        return tx

    def _refund_answer(self, return_code=1, **values):
        return {'return_code': return_code, 'return_message': 'x', 'sub_return_code': 1,
                'sub_return_message': 'x', 'refund_id': 261110000099, **values}

    def test_provider_and_method_support_partial_refunds(self):
        self.assertEqual(self.zalopay.support_refund, 'partial')
        self.assertEqual(self.env['payment.method'].browse(self.payment_method_id).support_refund, 'partial')

    def test_refund_looks_up_the_trans_id_then_sends_a_signed_refund_and_waits(self):
        source = self._paid_source()
        with patch(SEND, side_effect=[self._query_answer(), self._refund_answer()]) as send:
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(send.call_args_list[0].args, ('POST', '/v2/query'))
        self.assertEqual(send.call_args_list[1].args, ('POST', '/v2/refund'))
        data = send.call_args_list[1].kwargs['data']
        self.assertEqual((data['amount'], data['zp_trans_id']), (5000, 261110000012345))
        self.assertRegex(data['m_refund_id'], rf'^\d{{6}}_{APP_ID}_\d+$')
        self.assertEqual(data['m_refund_id'], refund.provider_reference)
        self.assertEqual(data['mac'], utils.sign_refund(
            APP_ID, data['zp_trans_id'], 5000, data['description'], data['timestamp'], KEY1))
        # ZaloPay only says it received the request.
        self.assertEqual((refund.operation, refund.amount, refund.state), ('refund', -5000, 'pending'))

    def test_refund_the_gateway_does_not_answer_is_pending_not_error(self):
        # Through the real request code of core, which wraps a timeout and an HTTP error in one `ValidationError`.
        source = self._paid_source()
        for failure, state in (
            (requests.exceptions.Timeout(), 'pending'),
            (requests.exceptions.ConnectionError(), 'pending'),
            (http_response(502), 'pending'),
            (http_response(403), 'error'),
        ):
            with self.subTest(failure=repr(failure)), mute_logger(ZALOPAY_TX, CORE_PROVIDER):
                with patch(REQUEST, side_effect=[http_response(200, self._query_answer()), failure]):
                    refund = source._refund(amount_to_refund=5000)
                self.assertEqual(refund.state, state)
                if state == 'pending':
                    self.assertIn('may or may not', refund.state_message)

    def test_refused_refund_is_an_error_with_the_zalopay_message(self):
        source = self._paid_source()
        refused = self._refund_answer(2, sub_return_message='Refund expired')
        with patch(SEND, side_effect=[self._query_answer(), refused]):
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(refund.state, 'error')
        self.assertIn('Refund expired', refund.state_message)

    def test_refund_of_an_order_zalopay_does_not_know_sends_nothing(self):
        source = self._paid_source()
        with patch(SEND, return_value=self._query_answer(2)) as send:
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(refund.state, 'error')

    def test_sync_refund_sends_a_signed_query_and_closes_the_refund(self):
        source = self._paid_source()
        with patch(SEND, side_effect=[self._query_answer(), self._refund_answer()]):
            refund = source._refund(amount_to_refund=5000)
        for answer, state in (
            (self._refund_answer(3), 'pending'),
            (self._refund_answer(2, sub_return_code=-1), 'pending'),
            (self._refund_answer(2, sub_return_code=-101), 'pending'),
            (self._refund_answer(2, sub_return_code=-14, sub_return_message='bad amount'), 'error'),
            (self._refund_answer(1), 'done'),
        ):
            refund.state = 'pending'
            with patch(SEND, return_value=answer) as send:
                refund._zalopay_sync_refund()
            self.assertEqual(send.call_args.args, ('POST', '/v2/query_refund'))
            data = send.call_args.kwargs['data']
            self.assertEqual(data['mac'], utils.sign_query_refund(
                APP_ID, refund.provider_reference, data['timestamp'], KEY1))
            self.assertEqual(refund.state, state, answer)

    def test_sync_refund_refuses_an_unusable_answer(self):
        source = self._paid_source()
        with patch(SEND, side_effect=[self._query_answer(), self._refund_answer()]):
            refund = source._refund(amount_to_refund=5000)
        with patch(SEND, return_value={'return_code': 7}), self.assertRaises(ValidationError):
            refund._zalopay_sync_refund()

    def test_cron_closes_pending_refunds_and_never_cancels_them(self):
        source = self._paid_source()
        with patch(SEND, side_effect=[self._query_answer(), self._refund_answer()]):
            refund = source._refund(amount_to_refund=5000)
        self._age(refund, 600)
        with patch(SEND, return_value=self._refund_answer(3)) as send:
            self.env['payment.transaction']._cron_zalopay_sync_pending()
            self._run_processing()
        self.assertEqual(send.call_args.args, ('POST', '/v2/query_refund'))
        self.assertEqual(refund.state, 'pending')
        with patch(SEND, return_value=self._refund_answer(1)):
            self.env['payment.transaction']._cron_zalopay_sync_pending()
            self._run_processing()
        self.assertEqual(refund.state, 'done')

import json
from unittest.mock import patch

import requests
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
PAY_PAGE = 'https://test-payment.momo.vn/v2/gateway/pay'
PAY_URL = f'{PAY_PAGE}?t=abc%3D&s=1'

REQUEST = 'odoo.addons.payment.models.payment_provider.requests.request'
CORE_PROVIDER = 'odoo.addons.payment.models.payment_provider'  # logs every HTTP error as ERROR


def http_response(status, body=None):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body or {}).encode()
    response.headers['Content-Type'] = 'application/json'
    return response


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
        for url in ('http://example.test', 'example.test', 'https://'):  # the gateway's answers rely on TLS
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.momo.momo_api_url = url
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
        self.assertEqual(values, {'api_url': PAY_PAGE, 'params': {'t': 'abc=', 's': '1'}})
        self.assertEqual(tx.provider_reference, body['orderId'])
        self.assertEqual(
            (body['amount'], body['partnerCode'], body['requestType']), ('20000', PARTNER_CODE, 'captureWallet'))
        self.assertEqual(body['orderInfo'], 'Thanh toan INV/2026/00001')
        self.assertTrue(body['redirectUrl'].endswith(MomoController._return_url))
        self.assertTrue(body['ipnUrl'].endswith(MomoController._ipn_url))
        self.assertEqual(body['signature'], utils.sign_create(body, ACCESS_KEY, SECRET_KEY))

    def test_payment_type_of_the_provider_is_the_request_type(self):
        self.momo.momo_request_type = 'payWithATM'
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value=self._created()) as send:
            tx._get_specific_rendering_values({})
        body = send.call_args.kwargs['json']
        self.assertEqual(body['requestType'], 'payWithATM')
        self.assertEqual(body['signature'], utils.sign_create(body, ACCESS_KEY, SECRET_KEY))

    def test_redirect_form_is_a_get_form_that_keeps_the_query_of_the_momo_page(self):
        # A browser replaces the query string of a GET form's action with the form fields.
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value=self._created()):
            html = tx._get_processing_values()['redirect_form_html']
        self.assertIn('method="get"', html)
        self.assertIn(f'action="{PAY_PAGE}"', html)
        self.assertIn('name="t"', html)
        self.assertIn('value="abc="', html)
        self.assertIn('name="s"', html)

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

    def test_ipn_with_a_body_that_is_not_json_is_a_400_not_an_error(self):
        for body in ('not json', b'\xff\xfe'):
            response = self.url_open(self._build_url(MomoController._ipn_url), data=body,
                                     headers={'Content-Type': 'application/json'})
            self.assertEqual(response.status_code, 400, body)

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

    def _paid_answer(self, **values):
        """A paid answer of the query API: MoMo names the order and the partner in it."""
        return {'resultCode': 0, 'amount': 20000, 'transId': 1, 'orderId': self.order_id, 'partnerCode': PARTNER_CODE,
                **values}

    def test_sync_refuses_a_paid_answer_about_another_order_or_partner(self):
        # No signature to check on a query answer: it must at least be about this payment of this partner.
        for other in ({'orderId': '999'}, {'partnerCode': 'MOMOB'}, {'orderId': None}):
            tx = self._create_momo_tx(reference=f"other-{other}")
            with self.subTest(other=other), patch(SEND, return_value=self._paid_answer(**other)), \
                    self.assertRaisesRegex(ValidationError, 'another payment'):
                tx._momo_sync()
            self.assertEqual(tx.state, 'draft')

    def test_sync_sends_a_signed_query_and_confirms(self):
        tx = self._create_momo_tx()
        with patch(SEND, return_value=self._paid_answer(transId=4088878653)) as send:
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
            return {'resultCode': 0, 'amount': 20000, 'transId': 1, 'orderId': order_id, 'partnerCode': PARTNER_CODE}

        with patch(SEND, autospec=True, side_effect=send), mute_logger(MOMO_TX):
            self.env['payment.transaction']._cron_momo_sync_pending()
        self.assertEqual(paid.state, 'done')
        self.assertEqual(broken.state, 'draft')
        self.assertEqual(young.state, 'draft')
        self.assertEqual(abandoned.state, 'cancel')

    # --- refund ---------------------------------------------------------------

    def _paid_source(self):
        tx = self._create_momo_tx()
        tx._set_done()
        return tx

    def test_provider_and_method_support_partial_refunds(self):
        self.assertEqual(self.momo.support_refund, 'partial')
        self.assertEqual(self.env['payment.method'].browse(self.payment_method_id).support_refund, 'partial')

    def test_refund_looks_up_the_trans_id_then_sends_a_signed_refund(self):
        source = self._paid_source()
        answers = [self._paid_answer(transId=4088878653), {'resultCode': 0, 'message': 'Successful.'}]
        with patch(SEND, side_effect=answers) as send:
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(send.call_args_list[0].args, ('POST', const.QUERY_ENDPOINT))
        self.assertEqual(send.call_args_list[0].kwargs['json']['orderId'], self.order_id)
        self.assertEqual(send.call_args_list[1].args, ('POST', const.REFUND_ENDPOINT))
        body = send.call_args_list[1].kwargs['json']
        self.assertEqual((body['amount'], body['transId']), (5000, 4088878653))
        self.assertEqual(body['orderId'], refund.provider_reference)
        self.assertTrue(body['orderId'].startswith('R'))
        self.assertEqual(body['signature'], utils.sign_refund(body, ACCESS_KEY, SECRET_KEY))
        self.assertEqual((refund.operation, refund.amount, refund.state), ('refund', -5000, 'done'))

    def test_refund_in_progress_stays_pending(self):
        source = self._paid_source()
        answers = [self._paid_answer(), {'resultCode': 7000, 'message': 'processing'}]
        with patch(SEND, side_effect=answers):
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(refund.state, 'pending')

    def test_refund_the_gateway_does_not_answer_is_pending_not_error(self):
        # Through the real request code of core, which wraps a timeout and an HTTP error in one `ValidationError`.
        source = self._paid_source()
        for failure, state in (
            (requests.exceptions.Timeout(), 'pending'),
            (requests.exceptions.ConnectionError(), 'pending'),
            (http_response(502), 'pending'),
            (http_response(403), 'error'),
        ):
            with self.subTest(failure=repr(failure)), mute_logger(MOMO_TX, CORE_PROVIDER):
                with patch(REQUEST, side_effect=[http_response(200, self._paid_answer()), failure]):
                    refund = source._refund(amount_to_refund=5000)
                self.assertEqual(refund.state, state)
                if state == 'pending':
                    self.assertIn('may or may not', refund.state_message)

    def test_refused_refund_is_an_error_with_the_momo_message(self):
        source = self._paid_source()
        answers = [self._paid_answer(), {'resultCode': 1080, 'message': 'Refund not allowed'}]
        with patch(SEND, side_effect=answers):
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(refund.state, 'error')
        self.assertIn('Refund not allowed', refund.state_message)

    def test_refund_of_a_payment_momo_does_not_know_sends_nothing(self):
        source = self._paid_source()
        with patch(SEND, return_value={'resultCode': 42, 'message': 'Order not found'}) as send:
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(refund.state, 'error')

    def test_cron_leaves_refund_transactions_alone(self):
        source = self._paid_source()
        with patch(SEND, side_effect=[self._paid_answer(), {'resultCode': 7000}]):
            refund = source._refund(amount_to_refund=5000)
        self._age(refund, 120)
        with patch(SEND) as send:
            self.env['payment.transaction']._cron_momo_sync_pending()
        send.assert_not_called()
        self.assertEqual(refund.state, 'pending')

import json
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import requests
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_vnpay import const, utils
from odoo.addons.payment_vn_vnpay.controllers.main import VnpayController
from odoo.addons.payment_vn_vnpay.tests.common import HASH_SECRET, TMN_CODE, VnpayCommon
from odoo.exceptions import ValidationError
from odoo.fields import Datetime
from odoo.tests import tagged
from odoo.tools import mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
PAYMENT_TX = 'odoo.addons.payment.models.payment_transaction'
VNPAY_TX = 'odoo.addons.payment_vn_vnpay.models.payment_transaction'
VNPAY_CTRL = 'odoo.addons.payment_vn_vnpay.controllers.main'

REQUEST = 'odoo.addons.payment.models.payment_provider.requests.request'
CORE_PROVIDER = 'odoo.addons.payment.models.payment_provider'  # logs every HTTP error as ERROR


def http_response(status, body=None):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body or {}).encode()
    response.headers['Content-Type'] = 'application/json'
    return response


@tagged('post_install', '-at_install')
class VnpayTest(VnpayCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.vnpay._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._get_compatible_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.vnpay in providers, expected, currency.name)

    def test_urls_follow_the_provider_state_unless_overridden(self):
        self.vnpay.state = 'test'
        self.assertEqual(self.vnpay._vnpay_get_payment_url(), const.SANDBOX_PAYMENT_URL)
        self.assertEqual(self.vnpay._vnpay_get_api_url(), const.SANDBOX_API_URL)
        self.vnpay.state = 'enabled'
        self.assertEqual(self.vnpay._vnpay_get_payment_url(), const.PRODUCTION_PAYMENT_URL)
        for url in ('http://example.test', 'example.test', 'https://'):  # the gateway's answers rely on TLS
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.vnpay.vnpay_payment_url = url
        self.vnpay.vnpay_payment_url = 'https://example.test/pay'
        self.assertEqual(self.vnpay._vnpay_get_payment_url(), 'https://example.test/pay')

    # --- payment request ------------------------------------------------------

    def test_rendering_values_are_signed_and_keep_the_txn_ref(self):
        tx = self._create_transaction('redirect', reference='INV/2026/00001')
        values = tx._get_specific_rendering_values({})
        params = values['params']
        self.assertEqual(values['api_url'], const.SANDBOX_PAYMENT_URL)
        self.assertEqual(tx.provider_reference, params['vnp_TxnRef'])
        self.assertEqual(params['vnp_Amount'], 2000000)  # dong x100
        self.assertEqual(params['vnp_TmnCode'], TMN_CODE)
        self.assertEqual(params['vnp_OrderInfo'], 'Thanh toan INV2026 00001'.replace(' 00001', '00001'))
        self.assertTrue(params['vnp_ReturnUrl'].endswith(VnpayController._return_url))
        self.assertTrue(utils.verify(params, HASH_SECRET))
        # The date replayed by querydr is the one of the record, in GMT+7.
        self.assertEqual(params['vnp_CreateDate'], utils.vn_date(tx.create_date))

    def test_redirect_form_is_a_get_form_with_every_field(self):
        tx = self._create_transaction('redirect')
        html = tx._get_processing_values()['redirect_form_html']
        self.assertIn('method="get"', html)
        self.assertIn('name="vnp_SecureHash"', html)
        self.assertIn(f'action="{const.SANDBOX_PAYMENT_URL}"', html)

    # --- return from checkout -------------------------------------------------

    def _open(self, url, params):
        return self.url_open(self._build_url(url), params=params)

    def test_return_with_a_good_signature_confirms(self):
        tx = self._create_vnpay_tx()
        response = self._open(VnpayController._return_url, self._return_data())
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(tx.state, 'done')

    @mute_logger(VNPAY_CTRL)
    def test_return_with_a_bad_signature_changes_nothing(self):
        tx = self._create_vnpay_tx()
        data = self._return_data()
        data['vnp_Amount'] = '100'
        self._open(VnpayController._return_url, data)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(VNPAY_CTRL)
    def test_return_cannot_fail_a_transaction_without_the_secret(self):
        tx = self._create_vnpay_tx()
        self._open(VnpayController._return_url, {'vnp_TxnRef': self.txn_ref, 'vnp_ResponseCode': '24'})
        self.assertEqual(tx.state, 'draft')

    def test_customer_cancel_and_expiry_cancel_the_transaction(self):
        for code in ('24', '11'):
            tx = self._create_vnpay_tx(reference=f'c{code}')
            tx._process('vnpay', self._return_data(response_code=code, status='02'))
            self.assertEqual(tx.state, 'cancel', code)

    @mute_logger(PAYMENT_TX, VNPAY_TX)
    def test_a_failed_payment_is_an_error(self):
        tx = self._create_vnpay_tx()
        tx._process('vnpay', self._return_data(response_code='51', status='02'))
        self.assertEqual(tx.state, 'error')

    @mute_logger(PAYMENT_TX)
    def test_wrong_amount_is_an_error_not_a_payment(self):
        tx = self._create_vnpay_tx()
        tx._process('vnpay', self._return_data(vnp_Amount='1000000'))
        tx._process('vnpay', self._return_data(vnp_Amount='1000000'))
        self.assertEqual(tx.state, 'error')

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_vnpay_tx()
        tx._set_canceled()
        tx._process('vnpay', self._return_data())
        self.assertEqual(tx.state, 'done')

    def test_suspected_transaction_stays_pending(self):
        tx = self._create_vnpay_tx()
        tx._process('vnpay', self._return_data(response_code='07', status='07'))
        self.assertEqual(tx.state, 'pending')

    # --- IPN ------------------------------------------------------------------

    def _ipn(self, data):
        response = self._open(VnpayController._ipn_url, data)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_ipn_confirms_and_acknowledges(self):
        tx = self._create_vnpay_tx()
        self.assertEqual(self._ipn(self._return_data()), const.IPN_OK)
        self.assertEqual(tx.state, 'done')

    def test_ipn_replay_is_already_confirmed(self):
        tx = self._create_vnpay_tx()
        data = self._return_data()
        self._ipn(data)
        self.assertEqual(self._ipn(data), const.IPN_ALREADY_CONFIRMED)
        self.assertEqual(tx.state, 'done')

    @mute_logger(VNPAY_CTRL)
    def test_ipn_with_a_bad_signature_is_refused(self):
        tx = self._create_vnpay_tx()
        data = self._return_data()
        data['vnp_Amount'] = '100'
        self.assertEqual(self._ipn(data), const.IPN_INVALID_CHECKSUM)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(VNPAY_CTRL)
    def test_a_message_signed_for_another_terminal_is_refused(self):
        # Same hash secret, another terminal code: the message is not about this provider's payment.
        tx = self._create_vnpay_tx()
        data = self._return_data(vnp_TmnCode='OTHERTMN')
        self.assertEqual(self._ipn(data), const.IPN_INVALID_CHECKSUM)
        self._open(VnpayController._return_url, data)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(PAYMENT_TX)
    def test_ipn_for_an_unknown_order(self):
        self.assertEqual(self._ipn(self._return_data(vnp_TxnRef='42')), const.IPN_NOT_FOUND)

    @mute_logger(VNPAY_CTRL)
    def test_ipn_with_another_amount_is_refused_and_left_in_error(self):
        tx = self._create_vnpay_tx()
        self.assertEqual(self._ipn(self._return_data(vnp_Amount='1000000')), const.IPN_INVALID_AMOUNT)
        self.assertEqual(tx.state, 'error')  # a trace for the accountant, like the POS `mismatch`

    @mute_logger(VNPAY_CTRL)
    def test_ipn_with_a_garbled_amount_is_refused_without_a_crash(self):
        tx = self._create_vnpay_tx()
        self.assertEqual(self._ipn(self._return_data(vnp_Amount='abc')), const.IPN_INVALID_AMOUNT)
        self.assertEqual(tx.state, 'draft')

    def test_ipn_of_a_cancelled_payment_is_acknowledged(self):
        tx = self._create_vnpay_tx()
        self.assertEqual(self._ipn(self._return_data(response_code='24', status='02')), const.IPN_OK)
        self.assertEqual(tx.state, 'cancel')

    def test_routes_do_not_open_a_session(self):
        for route in (VnpayController.vnpay_return_from_checkout, VnpayController.vnpay_ipn):
            self.assertIs(route.original_routing['save_session'], False)

    # --- querydr --------------------------------------------------------------

    def test_sync_sends_a_signed_query_and_confirms(self):
        tx = self._create_vnpay_tx()
        with patch(SEND, return_value=self._query_response()) as send:
            tx._vnpay_sync()
        body = send.call_args.kwargs['json']
        self.assertEqual(body['vnp_TxnRef'], self.txn_ref)
        self.assertEqual(body['vnp_TransactionDate'], utils.vn_date(tx.create_date))
        self.assertEqual(body['vnp_SecureHash'], utils.sign_query_request(
            body['vnp_RequestId'], body['vnp_Version'], TMN_CODE, body['vnp_TxnRef'],
            body['vnp_TransactionDate'], body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'],
            HASH_SECRET))
        self.assertEqual(tx.state, 'done')

    def test_sync_not_finished_is_pending(self):
        tx = self._create_vnpay_tx()
        with patch(SEND, return_value=self._query_response(status='01')):
            tx._vnpay_sync()
        self.assertEqual(tx.state, 'pending')

    def test_sync_of_a_payment_vnpay_never_saw_changes_nothing(self):
        tx = self._create_vnpay_tx()
        with patch(SEND, return_value=self._query_response(response_code='91')):
            tx._vnpay_sync()
        self.assertEqual(tx.state, 'draft')

    def test_sync_refuses_an_unsigned_answer(self):
        tx = self._create_vnpay_tx()
        answer = {**self._query_response(), 'vnp_Amount': '1'}
        with patch(SEND, return_value=answer), self.assertRaises(ValidationError):
            tx._vnpay_sync()
        self.assertEqual(tx.state, 'draft')

    # --- cron -----------------------------------------------------------------

    def _age(self, txs, minutes):
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id IN %s",
            (Datetime.subtract(Datetime.now(), minutes=minutes), tuple(txs.ids)))
        self.env.invalidate_all()

    def test_cron_syncs_cancels_and_survives_failures(self):
        paid, young, broken, abandoned = (
            self._create_vnpay_tx(reference=ref) for ref in ('paid', 'young', 'broken', 'abandoned'))
        paid.provider_reference, broken.provider_reference, abandoned.provider_reference = '1', '2', '3'
        self._age(paid | broken, 10)
        self._age(abandoned, 60)

        def send(self_, method, endpoint, json=None, **kwargs):
            ref = json['vnp_TxnRef']
            if ref == '2':
                raise ValidationError("down")
            if ref == '3':
                return self._query_response(response_code='91', vnp_TxnRef='3')
            return self._query_response(vnp_TxnRef='1')

        with patch(SEND, autospec=True, side_effect=send), mute_logger(VNPAY_TX):
            self.env['payment.transaction']._cron_vnpay_sync_pending()
        self.assertEqual(paid.state, 'done')
        self.assertEqual(broken.state, 'draft')
        self.assertEqual(young.state, 'draft')
        self.assertEqual(abandoned.state, 'cancel')

    def test_query_string_roundtrip_matches_what_a_browser_sends(self):
        # The checkout form is submitted by a browser: its encoding must not change what VNPay recomputes.
        tx = self._create_transaction('redirect', reference='S 1+1')
        params = tx._get_specific_rendering_values({})['params']
        sent = dict(parse_qsl(urlsplit('?' + utils.to_query(params)).query))
        self.assertEqual(sent['vnp_ReturnUrl'], params['vnp_ReturnUrl'])
        self.assertTrue(utils.verify({**sent, 'vnp_SecureHash': params['vnp_SecureHash']}, HASH_SECRET))

    # --- refund ---------------------------------------------------------------

    def _paid_source(self):
        tx = self._create_vnpay_tx()
        tx._set_done()
        return tx

    def test_provider_and_method_support_partial_refunds(self):
        self.assertEqual(self.vnpay.support_refund, 'partial')
        self.assertEqual(self.env['payment.method'].browse(self.payment_method_id).support_refund, 'partial')

    def test_partial_refund_sends_a_signed_request_and_is_done(self):
        source = self._paid_source()
        with patch(SEND, return_value=self._refund_response()) as send:
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(send.call_args.args, ('POST', ''))
        body = send.call_args.kwargs['json']
        self.assertEqual((body['vnp_Command'], body['vnp_TransactionType']), ('refund', const.REFUND_PARTIAL))
        self.assertEqual((body['vnp_TxnRef'], body['vnp_Amount']), (self.txn_ref, 500000))
        self.assertEqual(body['vnp_TransactionDate'], utils.vn_date(source.create_date))
        self.assertEqual(body['vnp_SecureHash'], utils.sign_refund_request(
            body['vnp_RequestId'], body['vnp_Version'], TMN_CODE, body['vnp_TransactionType'], body['vnp_TxnRef'],
            body['vnp_Amount'], body['vnp_TransactionNo'], body['vnp_TransactionDate'], body['vnp_CreateBy'],
            body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'], HASH_SECRET))
        self.assertEqual(refund.provider_reference, body['vnp_RequestId'])
        self.assertEqual((refund.operation, refund.amount, refund.state), ('refund', -5000, 'done'))

    def test_refunding_the_whole_payment_is_type_02(self):
        source = self._paid_source()
        with patch(SEND, return_value=self._refund_response()) as send:
            source._refund()
        self.assertEqual(send.call_args.kwargs['json']['vnp_TransactionType'], const.REFUND_FULL)

    def test_refund_the_gateway_does_not_answer_is_pending_not_error(self):
        # Through the real request code of core, which wraps a timeout and an HTTP error in one `ValidationError`.
        source = self._paid_source()
        for failure, state in (
            (requests.exceptions.Timeout(), 'pending'),
            (requests.exceptions.ConnectionError(), 'pending'),
            (http_response(502), 'pending'),
            (http_response(403), 'error'),
        ):
            with self.subTest(failure=repr(failure)), mute_logger(VNPAY_TX, CORE_PROVIDER):
                with patch(REQUEST, side_effect=[failure]):
                    refund = source._refund(amount_to_refund=5000)
                self.assertEqual(refund.state, state)
                if state == 'pending':
                    self.assertIn('may or may not', refund.state_message)

    def test_refused_refund_is_an_error_with_the_vnpay_message(self):
        source = self._paid_source()
        refused = {'vnp_ResponseCode': '94', 'vnp_Message': 'Duplicate request'}
        with patch(SEND, return_value=refused):
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(refund.state, 'error')
        self.assertIn('Duplicate request', refund.state_message)

    def test_rejected_refund_status_is_an_error(self):
        source = self._paid_source()
        with patch(SEND, return_value=self._refund_response(status='09')):
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(refund.state, 'error')

    def test_unsigned_refund_answer_is_pending_for_a_person(self):
        source = self._paid_source()
        answer = {**self._refund_response(), 'vnp_Amount': '1'}
        with patch(SEND, return_value=answer), mute_logger(VNPAY_TX, CORE_PROVIDER):
            refund = source._refund(amount_to_refund=5000)
        self.assertEqual(refund.state, 'pending')

    def test_cron_leaves_refund_transactions_alone(self):
        source = self._paid_source()
        answer = {**self._refund_response(), 'vnp_Amount': '1'}
        with patch(SEND, return_value=answer), mute_logger(VNPAY_TX, CORE_PROVIDER):
            refund = source._refund(amount_to_refund=5000)
        self._age(refund, 600)
        with patch(SEND) as send:
            self.env['payment.transaction']._cron_vnpay_sync_pending()
        send.assert_not_called()
        self.assertEqual(refund.state, 'pending')

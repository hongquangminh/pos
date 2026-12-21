from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from odoo.addons.pos_payment_vn_vnpay import utils
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

TMN_CODE = 'TESTTMN1'
SECRET = 'SECRETKEY123'
POST = 'requests.post'
CONTROLLER = 'odoo.addons.pos_payment_vn_vnpay.controllers.main'


class FakeResponse:
    def __init__(self, data, text='', status_code=200):
        self.data, self.text, self.status_code = data, text, status_code

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


@tagged('post_install', '-at_install')
class TestVnpayFlow(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'vnpay', 'vnpay_tmn_code': TMN_CODE, 'vnpay_hash_secret': SECRET,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})

    def _new_intent(self, amount=2000):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': amount,
            'pos_order_ref': 'Order 00001-001-0001',
        })
        self.account._create_payment(intent)
        return intent

    def _result(self, intent, response_code='00', status='00', **values):
        """Query string of a return URL / IPN, signed like VNPay signs it."""
        data = {
            'vnp_TmnCode': TMN_CODE, 'vnp_Amount': str(intent.amount * 100), 'vnp_BankCode': 'NCB',
            'vnp_OrderInfo': 'Thanh toan POS', 'vnp_PayDate': '20261110120130', 'vnp_ResponseCode': response_code,
            'vnp_TransactionNo': '14123456', 'vnp_TransactionStatus': status, 'vnp_TxnRef': intent.provider_ref,
            **values,
        }
        data['vnp_SecureHash'] = utils.sign(data, SECRET)
        return data

    def _query_answer(self, intent, status='00', response_code='00', **values):
        data = {
            'vnp_ResponseId': 'R1', 'vnp_Command': 'querydr', 'vnp_ResponseCode': response_code,
            'vnp_Message': 'Success', 'vnp_TmnCode': TMN_CODE, 'vnp_TxnRef': intent.provider_ref,
            'vnp_Amount': str(intent.amount * 100), 'vnp_BankCode': 'NCB', 'vnp_PayDate': '20261110120130',
            'vnp_TransactionNo': '14123456', 'vnp_TransactionType': '01', 'vnp_TransactionStatus': status,
            'vnp_OrderInfo': 'Query', **values,
        }
        data['vnp_SecureHash'] = utils.sign_query_response(data, TMN_CODE, SECRET)
        return data

    def _ipn(self, data):
        response = self.url_open('/vn_pay/vnpay/ipn', params=data)
        self.assertEqual(response.status_code, 200)
        return response.json()['RspCode']

    # --- QR and payment link --------------------------------------------------

    def test_create_payment_gives_a_short_qr_link_and_a_signed_vnpay_url(self):
        intent = self._new_intent()
        self.assertTrue(intent.provider_ref.startswith('P'))
        self.assertIn(f'/vn_pay/vnpay/pay/{intent.id}/', intent.qr_code)
        self.assertLess(len(intent.qr_code), 140)
        url = urlsplit(intent.checkout_url)
        self.assertEqual(f'{url.scheme}://{url.netloc}{url.path}', 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html')
        params = dict(parse_qsl(url.query))
        self.assertEqual(params['vnp_Amount'], '200000')
        self.assertEqual(params['vnp_TxnRef'], intent.provider_ref)
        self.assertTrue(utils.verify(params, SECRET))
        self.assertEqual(params['vnp_CreateDate'], utils.vn_date(intent.create_date))

    def test_production_urls_when_the_sandbox_box_is_off(self):
        self.account.vnpay_sandbox = False
        self.assertIn('pay.vnpay.vn', self.account._vnpay_payment_url())
        for url in ('http://example.test', 'example.test', 'https://'):  # the gateway's answers rely on TLS
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.account.vnpay_payment_url = url
        self.account.vnpay_payment_url = 'https://example.test/pay'
        self.assertEqual(self.account._vnpay_payment_url(), 'https://example.test/pay')
        self.account.write({'vnpay_sandbox': True, 'vnpay_payment_url': False})

    def test_ipn_url_is_the_same_for_every_account(self):
        self.assertTrue(self.account.webhook_url.endswith('/vn_pay/vnpay/ipn'))

    def test_qr_link_forwards_to_vnpay_while_pending(self):
        intent = self._new_intent()
        response = self.url_open(urlsplit(intent.qr_code).path, allow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers['Location'], intent.checkout_url)

    def test_qr_link_is_dead_once_cancelled_or_with_a_wrong_token(self):
        intent = self._new_intent()
        path = urlsplit(intent.qr_code).path
        self.assertEqual(self.url_open(path[:-3] + 'aaa', allow_redirects=False).status_code, 404)
        # Non-ASCII text in the token is a wrong token too (`compare_digest` raises TypeError on it).
        self.assertEqual(self.url_open(path[:-3] + 'đđđ', allow_redirects=False).status_code, 404)
        intent._cancel()
        self.assertEqual(self.url_open(path, allow_redirects=False).status_code, 410)

    # --- IPN and return -------------------------------------------------------

    def test_ipn_pays_the_intent_and_a_replay_is_already_confirmed(self):
        intent = self._new_intent()
        data = self._result(intent)
        self.assertEqual(self._ipn(data), '00')
        self.assertEqual(self._ipn(data), '02')
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.provider_txn_id, intent.paid_amount), ('paid', '14123456', 2000))

    def test_ipn_with_a_bad_signature_is_refused(self):
        intent = self._new_intent()
        data = {**self._result(intent), 'vnp_Amount': '100'}
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._ipn(data), '97')
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_ipn_signed_for_another_terminal_is_refused(self):
        intent = self._new_intent()
        data = self._result(intent, vnp_TmnCode='OTHER')
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._ipn(data), '97')

    def test_ipn_for_an_unknown_reference(self):
        intent = self._new_intent()
        self.assertEqual(self._ipn(self._result(intent, vnp_TxnRef='P1')), '01')

    def test_ipn_with_another_amount_needs_a_person(self):
        intent = self._new_intent()
        self.assertEqual(self._ipn(self._result(intent, vnp_Amount='100000')), '00')
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 1000))

    def test_failed_payment_closes_the_intent_so_the_cashier_can_retry(self):
        for code, status in (('24', '02'), ('51', '02')):
            intent = self._new_intent()
            self.assertEqual(self._ipn(self._result(intent, response_code=code, status=status)), '00')
            intent.invalidate_recordset()
            self.assertEqual(intent.state, 'cancelled', code)

    def test_flagged_payment_stays_pending(self):
        intent = self._new_intent()
        self._ipn(self._result(intent, response_code='07', status='07'))
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_return_applies_the_signed_result_and_thanks_the_customer(self):
        intent = self._new_intent()
        response = self.url_open('/vn_pay/vnpay/return', params=self._result(intent))
        self.assertEqual(response.status_code, 200)
        self.assertIn('Payment received', response.text)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'paid')

    def test_return_with_a_bad_signature_changes_nothing(self):
        intent = self._new_intent()
        response = self.url_open('/vn_pay/vnpay/return', params={**self._result(intent), 'vnp_Amount': '1'})
        self.assertIn('not completed', response.text)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_routes_do_not_open_a_session(self):
        from odoo.addons.pos_payment_vn_vnpay.controllers.main import VnpayPosController
        for route in (VnpayPosController.vnpay_ipn, VnpayPosController.vnpay_return, VnpayPosController.vnpay_pay):
            self.assertIs(route.original_routing['save_session'], False)

    def test_the_generic_webhook_refuses_vnpay(self):
        response = self.url_open(f'/vn_pay/vnpay/{self.account.id}/webhook', data='{}',
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 401)

    def _intents(self, intent):
        """Every intent row of the payment: a second transfer on the same link is a row of its own."""
        return self.env['vn.payment.intent'].search([('provider_ref', '=like', f'{intent.provider_ref}%')])

    def test_ipn_without_a_hash_or_a_reference_is_refused(self):
        intent = self._new_intent()
        data = self._result(intent)
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._ipn({k: v for k, v in data.items() if k != 'vnp_SecureHash'}), '97')
        self.assertEqual(self._ipn({k: v for k, v in data.items() if k != 'vnp_TxnRef'}), '01')
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_ipn_hash_in_capitals_is_accepted(self):
        intent = self._new_intent()
        data = self._result(intent)
        data['vnp_SecureHash'] = data['vnp_SecureHash'].upper()
        self.assertEqual(self._ipn(data), '00')
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'paid')

    def test_ipn_signed_with_another_stores_secret_is_refused(self):
        other = self.env['vn.payment.account'].create({
            'name': 'Store B', 'provider': 'vnpay', 'vnpay_tmn_code': 'OTHERTMN', 'vnpay_hash_secret': 'OTHERSECRET',
        })
        intent = self._new_intent()
        data = self._result(intent, vnp_TmnCode='OTHERTMN')
        data['vnp_SecureHash'] = utils.sign(data, other.vnpay_hash_secret)
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._ipn(data), '97')
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_ipn_replay_of_a_mismatch_adds_no_row(self):
        intent = self._new_intent()
        data = self._result(intent, vnp_Amount='100000')
        self.assertEqual(self._ipn(data), '00')
        self.assertEqual(self._ipn(data), '00')
        self.assertEqual(self._intents(intent), intent)

    def test_ipn_of_a_second_transaction_is_kept_apart_and_not_duplicated(self):
        intent = self._new_intent()
        self.assertEqual(self._ipn(self._result(intent)), '00')
        second = self._result(intent, vnp_TransactionNo='14123499')
        self.assertEqual(self._ipn(second), '00')
        self.assertEqual(self._ipn(second), '00')
        extra = self._intents(intent) - intent
        self.assertEqual((extra.state, extra.provider_txn_id, extra.paid_amount), ('mismatch', '14123499', 2000))
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.provider_txn_id), ('paid', '14123456'))

    def test_ipn_after_the_cashier_cancelled_keeps_the_money_visible(self):
        intent = self._new_intent()
        intent._cancel()
        self.assertEqual(self._ipn(self._result(intent)), '00')
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.paid_amount, intent.provider_txn_id), ('mismatch', 2000, '14123456'))

    def test_failed_ipn_never_reopens_a_paid_intent(self):
        intent = self._new_intent()
        self._ipn(self._result(intent))
        self.assertEqual(self._ipn(self._result(intent, response_code='24', status='02')), '00')
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.paid_amount), ('paid', 2000))

    def test_ipn_response_and_transaction_status_must_both_say_paid(self):
        intent = self._new_intent()
        self._ipn(self._result(intent, response_code='00', status='01'))
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')
        self._ipn(self._result(intent, response_code='00', status='02'))
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'cancelled')

    def test_ipn_then_return_then_query_is_one_payment(self):
        intent = self._new_intent()
        self.assertEqual(self._ipn(self._result(intent)), '00')
        self.url_open('/vn_pay/vnpay/return', params=self._result(intent))
        self._query(intent, self._query_answer(intent))
        self.assertEqual(self._intents(intent), intent)
        self.assertEqual((intent.state, intent.paid_amount), ('paid', 2000))

    # --- querydr --------------------------------------------------------------

    def _query(self, intent, answer):
        with patch(POST, return_value=FakeResponse(answer)) as post:
            intent._apply_query()
        intent.invalidate_recordset()
        return post.call_args.kwargs['json']

    def test_query_pays_the_intent_with_a_signed_request(self):
        intent = self._new_intent()
        body = self._query(intent, self._query_answer(intent))
        self.assertEqual(intent.state, 'paid')
        self.assertEqual(body['vnp_TransactionDate'], utils.vn_date(intent.create_date))
        self.assertEqual(body['vnp_SecureHash'], utils.sign_query_request(
            body['vnp_RequestId'], body['vnp_Version'], TMN_CODE, body['vnp_TxnRef'], body['vnp_TransactionDate'],
            body['vnp_CreateDate'], body['vnp_IpAddr'], body['vnp_OrderInfo'], SECRET))
        self.assertLessEqual(len(body['vnp_RequestId']), 32)

    def test_query_not_finished_or_unknown_changes_nothing_and_failed_closes(self):
        for answer, state in (({'status': '01'}, 'pending'), ({'response_code': '91'}, 'pending'),
                              ({'status': '02'}, 'cancelled')):
            intent = self._new_intent()
            self._query(intent, self._query_answer(intent, **answer))
            self.assertEqual(intent.state, state, answer)

    def test_query_unknown_answer_needs_no_signature(self):
        intent = self._new_intent()
        self._query(intent, {'vnp_ResponseCode': '91', 'vnp_Message': 'Not found'})
        self.assertEqual(intent.state, 'pending')

    def test_query_with_a_forged_answer_is_refused(self):
        intent = self._new_intent()
        forged = {**self._query_answer(intent), 'vnp_Amount': '1'}
        with patch(POST, return_value=FakeResponse(forged)), self.assertRaises(UserError):
            intent._apply_query()
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_query_when_vnpay_is_down(self):
        import requests
        intent = self._new_intent()
        with patch(POST, side_effect=requests.ConnectionError('down')), self.assertRaises(UserError):
            intent._apply_query()
        with patch(POST, return_value=FakeResponse(ValueError('html'), text='<html>')), self.assertRaises(UserError):
            intent._apply_query()

    def test_query_goes_to_the_account_api_url(self):
        intent = self._new_intent()
        with patch(POST, return_value=FakeResponse(self._query_answer(intent))) as post:
            intent._apply_query()
        self.assertEqual(post.call_args.args[0], 'https://sandbox.vnpayment.vn/merchant_webapi/api/transaction')
        self.assertEqual(post.call_args.kwargs['timeout'], 10)
        body = post.call_args.kwargs['json']
        self.assertEqual((body['vnp_Command'], body['vnp_TmnCode'], body['vnp_TxnRef']),
                         ('querydr', TMN_CODE, intent.provider_ref))
        self.account.write({'vnpay_sandbox': False, 'vnpay_api_url': 'https://example.test/api'})
        with patch(POST, return_value=FakeResponse({'vnp_ResponseCode': '91'})) as post:
            self._new_intent()._apply_query()
        self.assertEqual(post.call_args.args[0], 'https://example.test/api')

    def test_query_with_another_amount_needs_a_person(self):
        intent = self._new_intent()
        self._query(intent, self._query_answer(intent, vnp_Amount='100000'))
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 1000))

    def test_query_answer_for_another_terminal_or_without_a_hash_is_refused(self):
        intent = self._new_intent()
        other = self._query_answer(intent)
        other['vnp_SecureHash'] = utils.sign_query_response(other, 'OTHERTMN', SECRET)
        unsigned = {k: v for k, v in self._query_answer(intent).items() if k != 'vnp_SecureHash'}
        for answer in (other, unsigned):
            with patch(POST, return_value=FakeResponse(answer)), self.assertRaises(UserError):
                intent._apply_query()
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_query_answer_that_is_not_an_object_is_an_error(self):
        intent = self._new_intent()
        with patch(POST, return_value=FakeResponse([])), self.assertRaises(UserError):
            intent._apply_query()

    def test_query_then_ipn_is_one_payment(self):
        intent = self._new_intent()
        self._query(intent, self._query_answer(intent))
        self.assertEqual(self._ipn(self._result(intent)), '02')
        self.assertEqual(self._intents(intent), intent)
        self.assertEqual((intent.state, intent.provider_txn_id), ('paid', '14123456'))

    # --- polling cron (lost IPN) ----------------------------------------------

    def test_cron_finds_a_payment_whose_ipn_was_lost(self):
        intent = self._new_intent()
        with patch(POST, return_value=FakeResponse(self._query_answer(intent))):
            self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual((intent.state, intent.paid_amount), ('paid', 2000))

    def test_cron_finds_money_that_came_after_the_cashier_cancelled(self):
        intent = self._new_intent()
        intent._cancel()
        intent.last_checked = False  # the cron waits a while before asking about a closed intent
        with patch(POST, return_value=FakeResponse(self._query_answer(intent))):
            self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 2000))

    def test_cron_survives_vnpay_being_down(self):
        import requests
        intent = self._new_intent()
        with patch(POST, side_effect=requests.ConnectionError('down')), \
                self.assertLogs('odoo.addons.pos_payment_vn_base.models.vn_payment_intent', 'WARNING'):
            self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(intent.state, 'pending')

    def test_check_connection_tells_a_working_terminal_from_a_refused_one(self):
        with patch(POST, return_value=FakeResponse({'vnp_ResponseCode': '91'})) as post:
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['ok'])
        self.assertEqual(post.call_args.kwargs['json']['vnp_Command'], 'querydr')
        refused = {'vnp_ResponseCode': '97', 'vnp_Message': 'Invalid signature'}
        with patch(POST, return_value=FakeResponse(refused)):
            (level, text), = self.account._vn_check_credentials()
        self.assertEqual(level, 'fail')
        self.assertIn('Invalid signature', text)

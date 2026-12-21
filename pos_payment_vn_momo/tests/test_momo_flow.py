from unittest.mock import patch

from odoo.addons.pos_payment_vn_momo import utils
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

PARTNER, ACCESS_KEY, SECRET = 'MOMOTEST', 'ACCESSKEY1', 'SECRETKEY123'
POST = 'requests.post'
CONTROLLER = 'odoo.addons.pos_payment_vn_momo.controllers.main'


class FakeResponse:
    def __init__(self, data, text='', status_code=200):
        self.data, self.text, self.status_code = data, text, status_code

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


@tagged('post_install', '-at_install')
class TestMomoFlow(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'momo', 'momo_partner_code': PARTNER,
            'momo_access_key': ACCESS_KEY, 'momo_secret_key': SECRET,
        })
        cls.other = cls.env['vn.payment.account'].create({
            'name': 'Store B', 'provider': 'momo', 'momo_partner_code': 'MOMOB',
            'momo_access_key': 'KEYB', 'momo_secret_key': 'SECRETB',
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})

    def _created(self, **values):
        return {'resultCode': 0, 'message': 'Successful.', 'payUrl': 'https://test-payment.momo.vn/v2/gateway/pay?t=1',
                'qrCodeUrl': 'momo://app?action=payWithApp&isScanQR=true&sid=1', **values}

    def _new_intent(self, amount=2000, answer=None):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': amount,
            'pos_order_ref': 'Order 00001-001-0001',
        })
        with patch(POST, return_value=FakeResponse(answer or self._created())) as post:
            self.account._create_payment(intent)
        self.created_url, self.created_body = post.call_args.args[0], post.call_args.kwargs['json']
        return intent

    def _result(self, intent, code=0, **values):
        """Body of an IPN / query string of a return, signed like MoMo signs it."""
        data = {
            'partnerCode': PARTNER, 'orderId': intent.provider_ref, 'requestId': 'R1', 'amount': intent.amount,
            'orderInfo': 'Thanh toan POS', 'orderType': 'momo_wallet', 'transId': 4088878653, 'resultCode': code,
            'message': 'Successful.', 'payType': 'qr', 'responseTime': 1762574400000, 'extraData': '', **values,
        }
        data['signature'] = utils.sign_result(data, ACCESS_KEY, SECRET)
        return data

    def _ipn(self, data, account=None):
        return self.url_open(f'/vn_pay/momo/{(account or self.account).id}/ipn', json=data)

    # --- QR and payment request -----------------------------------------------

    def test_create_payment_sends_a_signed_request_and_keeps_the_qr(self):
        intent = self._new_intent()
        body = self.created_body
        self.assertEqual(self.created_url, 'https://test-payment.momo.vn/v2/gateway/api/create')
        self.assertTrue(intent.provider_ref.startswith('P'))
        self.assertEqual(
            (body['orderId'], body['amount'], body['requestType']), (intent.provider_ref, '2000', 'captureWallet'))
        self.assertEqual(body['partnerCode'], PARTNER)
        self.assertTrue(body['ipnUrl'].endswith(f'/vn_pay/momo/{self.account.id}/ipn'))
        self.assertEqual(body['signature'], utils.sign_create(body, ACCESS_KEY, SECRET))
        self.assertEqual(intent.qr_code, 'momo://app?action=payWithApp&isScanQR=true&sid=1')
        self.assertEqual(intent.checkout_url, 'https://test-payment.momo.vn/v2/gateway/pay?t=1')

    def test_the_payment_page_is_the_qr_when_momo_sends_no_qr_code(self):
        intent = self._new_intent(answer=self._created(qrCodeUrl=None))
        self.assertEqual(intent.qr_code, intent.checkout_url)

    def test_production_url_when_the_sandbox_box_is_off(self):
        self.account.momo_sandbox = False
        self.assertEqual(self.account._momo_api_url(), 'https://payment.momo.vn')
        for url in ('http://example.test', 'example.test', 'https://'):  # the gateway's answers rely on TLS
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.account.momo_api_url = url
        self.account.momo_api_url = 'https://example.test'
        self.assertEqual(self.account._momo_api_url(), 'https://example.test')
        self.account.write({'momo_sandbox': True, 'momo_api_url': False})

    def test_each_account_has_its_own_ipn_url(self):
        self.assertTrue(self.account.webhook_url.endswith(f'/vn_pay/momo/{self.account.id}/ipn'))
        self.assertNotEqual(self.account.webhook_url, self.other.webhook_url)

    def test_momo_refusing_the_payment_is_an_error_for_the_cashier(self):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000})
        with patch(POST, return_value=FakeResponse({'resultCode': 11, 'message': 'Access denied'})), \
                self.assertRaises(UserError):
            self.account._create_payment(intent)
        with patch(POST, return_value=FakeResponse(ValueError('html'), text='<html>')), self.assertRaises(UserError):
            self.account._create_payment(intent)

    # --- IPN and return -------------------------------------------------------

    def test_ipn_pays_the_intent_and_a_replay_changes_nothing(self):
        intent = self._new_intent()
        data = self._result(intent)
        for _i in range(2):
            self.assertEqual(self._ipn(data).status_code, 204)
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.provider_txn_id, intent.paid_amount), ('paid', '4088878653', 2000))
        self.assertEqual(self.env['vn.payment.intent'].search_count([('provider_ref', 'like', intent.provider_ref)]), 1)

    def test_ipn_with_a_bad_signature_is_refused(self):
        intent = self._new_intent()
        data = {**self._result(intent), 'amount': 1}
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._ipn(data).status_code, 400)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_ipn_cannot_be_signed_with_another_accounts_secret(self):
        intent = self._new_intent()
        data = {**self._result(intent), 'partnerCode': 'MOMOB'}
        data['signature'] = utils.sign_result(data, 'KEYB', 'SECRETB')
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._ipn(data).status_code, 400)
        # The same order on the route of the other account is unknown there.
        self.assertEqual(self._ipn(data, self.other).status_code, 204)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_ipn_for_an_unknown_order_is_acknowledged(self):
        intent = self._new_intent()
        self.assertEqual(self._ipn(self._result(intent, orderId='P1')).status_code, 204)

    def test_ipn_that_is_not_json_is_refused(self):
        response = self.url_open(f'/vn_pay/momo/{self.account.id}/ipn', data='[1]',
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 400)

    def test_ipn_with_a_body_that_is_not_json_is_a_400_not_an_error(self):
        for body in ('not json', b'\xff\xfe'):
            response = self.url_open(f'/vn_pay/momo/{self.account.id}/ipn', data=body,
                                     headers={'Content-Type': 'application/json'})
            self.assertEqual(response.status_code, 400, body)

    def test_ipn_with_another_amount_needs_a_person(self):
        intent = self._new_intent()
        self.assertEqual(self._ipn(self._result(intent, amount=1000)).status_code, 204)
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 1000))

    def test_refused_or_expired_payment_closes_the_intent_so_the_cashier_can_retry(self):
        for code in (1002, 1005, 1006, 1007):
            intent = self._new_intent()
            self.assertEqual(self._ipn(self._result(intent, code=code)).status_code, 204)
            intent.invalidate_recordset()
            self.assertEqual(intent.state, 'cancelled', code)

    def test_payment_in_progress_stays_pending(self):
        intent = self._new_intent()
        self._ipn(self._result(intent, code=7000))
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_return_applies_the_signed_result_and_thanks_the_customer(self):
        intent = self._new_intent()
        params = {k: str(v) for k, v in self._result(intent).items()}
        response = self.url_open(f'/vn_pay/momo/{self.account.id}/return', params=params)
        self.assertIn('Payment received', response.text)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'paid')

    def test_return_with_a_bad_signature_changes_nothing(self):
        intent = self._new_intent()
        params = {k: str(v) for k, v in {**self._result(intent), 'amount': 1}.items()}
        response = self.url_open(f'/vn_pay/momo/{self.account.id}/return', params=params)
        self.assertIn('not completed', response.text)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_routes_do_not_open_a_session(self):
        from odoo.addons.pos_payment_vn_momo.controllers.main import MomoPosController
        for route in (MomoPosController.momo_ipn, MomoPosController.momo_return):
            self.assertIs(route.original_routing['save_session'], False)

    def test_the_generic_webhook_refuses_momo(self):
        response = self.url_open(f'/vn_pay/momo/{self.account.id}/webhook', data='{}',
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 401)

    # --- query ----------------------------------------------------------------

    def _query(self, intent, answer):
        """Ask MoMo about `intent`; MoMo names the order and the partner in its answer, as it does."""
        answer = {'partnerCode': PARTNER, 'orderId': intent.provider_ref, **answer}
        with patch(POST, return_value=FakeResponse(answer)) as post:
            intent._apply_query()
        intent.invalidate_recordset()
        return post.call_args.kwargs['json']

    def test_card_payment_type_shows_the_web_page_as_the_qr(self):
        self.account.momo_request_type = 'payWithCC'
        intent = self._new_intent(answer=self._created())
        self.assertEqual(intent.qr_code, intent.checkout_url)
        self.assertTrue(intent.qr_code.startswith('https://'))

    def test_query_pays_the_intent_with_a_signed_request(self):
        intent = self._new_intent()
        body = self._query(intent, {'resultCode': 0, 'amount': 2000, 'transId': 4088878653})
        self.assertEqual((intent.state, intent.provider_txn_id), ('paid', '4088878653'))
        self.assertEqual(body['orderId'], intent.provider_ref)
        self.assertEqual(body['signature'], utils.sign_query(body, ACCESS_KEY, SECRET))

    def test_query_in_progress_or_unknown_changes_nothing_and_expired_closes(self):
        cases = ((1000, 'pending'), (7000, 'pending'), (42, 'pending'), (1005, 'cancelled'), (1007, 'cancelled'))
        for code, state in cases:
            intent = self._new_intent()
            self._query(intent, {'resultCode': code, 'amount': 2000})
            self.assertEqual(intent.state, state, code)

    def test_query_with_another_amount_needs_a_person(self):
        intent = self._new_intent()
        self._query(intent, {'resultCode': 0, 'amount': 1000, 'transId': 1})
        self.assertEqual(intent.state, 'mismatch')

    def test_a_paid_answer_about_another_order_or_partner_is_refused(self):
        # No signature to check on a query answer: it must at least be about this payment of this partner.
        for other in ({'orderId': 'P999'}, {'partnerCode': 'MOMOB'}, {'orderId': None}):
            intent = self._new_intent()
            with self.subTest(other=other), self.assertRaisesRegex(UserError, 'another payment'):
                self._query(intent, {'resultCode': 0, 'amount': 2000, 'transId': 1, **other})
            self.assertEqual(intent.state, 'pending')

    def test_query_when_momo_is_down(self):
        import requests
        intent = self._new_intent()
        with patch(POST, side_effect=requests.ConnectionError('down')), self.assertRaises(UserError):
            intent._apply_query()
        with patch(POST, return_value=FakeResponse(ValueError('html'), text='<html>')), self.assertRaises(UserError):
            intent._apply_query()

    def test_check_connection_tells_a_working_partner_from_a_refused_one(self):
        with patch(POST, return_value=FakeResponse({'resultCode': 42, 'message': 'Order not found'})) as post:
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['ok'])
        self.assertEqual(post.call_args.args[0], 'https://test-payment.momo.vn/v2/gateway/api/query')
        with patch(POST, return_value=FakeResponse({'resultCode': 13, 'message': 'Authentication failed'})):
            (level, text), = self.account._vn_check_credentials()
        self.assertEqual(level, 'fail')
        self.assertIn('Authentication failed', text)

import json
from unittest.mock import patch

import requests
from odoo.addons.pos_payment_vn_zalopay import utils
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

APP_ID = '2553'
KEY1 = 'key-one'
KEY2 = 'key-two'
POST = 'requests.post'
CONTROLLER = 'odoo.addons.pos_payment_vn_zalopay.controllers.main'
QR = '00020101021226420010vn.zalopay0203001'
ORDER_URL = 'https://qcgateway.zalopay.vn/openinapp?order=abc'


class FakeResponse:
    def __init__(self, data, text='', status_code=200):
        self.data, self.text, self.status_code = data, text, status_code

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


@tagged('post_install', '-at_install')
class TestZalopayFlow(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'zalopay',
            'zalopay_app_id': APP_ID, 'zalopay_key1': KEY1, 'zalopay_key2': KEY2,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})

    def _new_intent(self, amount=2000, answer=None):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': amount,
            'pos_order_ref': 'Order 00001-001-0001',
        })
        answer = answer or {'return_code': 1, 'order_url': ORDER_URL, 'qr_code': QR}
        with patch(POST, return_value=FakeResponse(answer)) as post:
            self.account._create_payment(intent)
        self.create_call = post.call_args
        return intent

    def _callback_body(self, intent, key2=KEY2, **values):
        data = {
            'app_id': int(APP_ID), 'app_trans_id': intent.provider_ref, 'app_time': 1762574400123,
            'app_user': 'pos', 'amount': intent.amount, 'embed_data': '{}', 'item': '[]',
            'zp_trans_id': 261110000012345, 'server_time': 1762574430000, 'channel': 38, 'merchant_user_id': 'x',
            'user_fee_amount': 0, 'discount_amount': 0, **values,
        }
        data = json.dumps(data)
        return {'data': data, 'mac': utils._hmac(data, key2), 'type': 1}

    def _callback(self, body, account=None):
        response = self.url_open(
            f'/vn_pay/zalopay/{(account or self.account).id}/callback', data=json.dumps(body),
            headers={'Content-Type': 'application/json'})
        return response.status_code, response.json() if response.status_code == 200 else None

    # --- create ---------------------------------------------------------------

    def test_create_payment_signs_the_order_and_keeps_the_qr(self):
        intent = self._new_intent()
        order = self.create_call.kwargs['data']
        url = self.create_call.args[0]
        self.assertEqual(url, 'https://sb-openapi.zalopay.vn/v2/create')
        self.assertEqual(order['app_trans_id'], intent.provider_ref)
        self.assertRegex(intent.provider_ref, r'^\d{6}_\d{13}$')
        self.assertEqual(order['amount'], 2000)
        self.assertEqual(order['mac'], utils.sign_create(
            APP_ID, intent.provider_ref, order['app_user'], 2000, order['app_time'], order['embed_data'],
            order['item'], KEY1))
        self.assertTrue(order['callback_url'].endswith(f'/vn_pay/zalopay/{self.account.id}/callback'))
        self.assertEqual((intent.qr_code, intent.checkout_url), (QR, ORDER_URL))

    def test_without_a_vietqr_the_qr_is_the_order_link(self):
        intent = self._new_intent(answer={'return_code': 1, 'order_url': ORDER_URL})
        self.assertEqual(intent.qr_code, ORDER_URL)

    def test_create_payment_refused_or_unreachable(self):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000})
        refused = {'return_code': 2, 'sub_return_code': -402, 'sub_return_message': 'Chu ky khong hop le'}
        with patch(POST, return_value=FakeResponse(refused)), self.assertRaisesRegex(UserError, 'Chu ky'):
            self.account._create_payment(intent)
        with patch(POST, side_effect=requests.ConnectionError('down')), self.assertRaises(UserError):
            self.account._create_payment(intent)
        with patch(POST, return_value=FakeResponse(ValueError('html'), text='<html>')), self.assertRaises(UserError):
            self.account._create_payment(intent)

    def test_api_url_follows_the_sandbox_box(self):
        self.assertEqual(self.account._zalopay_api_url(), 'https://sb-openapi.zalopay.vn')
        self.account.zalopay_sandbox = False
        self.assertEqual(self.account._zalopay_api_url(), 'https://openapi.zalopay.vn')
        for url in ('http://example.test', 'example.test', 'https://'):  # the gateway's answers rely on TLS
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.account.zalopay_api_url = url
        self.account.zalopay_api_url = 'https://example.test/'
        self.assertEqual(self.account._zalopay_api_url(), 'https://example.test')
        self.account.write({'zalopay_sandbox': True, 'zalopay_api_url': False})

    def test_webhook_url_is_the_callback_route_of_the_account(self):
        self.assertTrue(self.account.webhook_url.endswith(f'/vn_pay/zalopay/{self.account.id}/callback'))

    # --- callback -------------------------------------------------------------

    def test_callback_pays_the_intent_and_a_replay_changes_nothing(self):
        intent = self._new_intent()
        body = self._callback_body(intent)
        for _i in range(2):
            self.assertEqual(self._callback(body), (200, {'return_code': 1, 'return_message': 'success'}))
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.provider_txn_id, intent.paid_amount),
                         ('paid', '261110000012345', 2000))

    def test_callback_with_a_bad_mac_is_refused(self):
        intent = self._new_intent()
        with self.assertLogs(CONTROLLER, 'WARNING'):
            status, answer = self._callback(self._callback_body(intent, key2='wrong'))
        self.assertEqual((status, answer['return_code']), (200, -1))
        tampered = self._callback_body(intent)
        tampered['data'] = tampered['data'].replace('2000', '1')
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._callback(tampered)[1]['return_code'], -1)
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'pending')

    def test_callback_of_another_app_is_refused(self):
        intent = self._new_intent()
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._callback(self._callback_body(intent, app_id=1))[1]['return_code'], -1)

    def test_callback_that_is_not_an_order_is_refused(self):
        intent = self._new_intent()
        with self.assertLogs(CONTROLLER, 'WARNING'):
            self.assertEqual(self._callback({**self._callback_body(intent), 'type': 2})[1]['return_code'], -1)

    def test_callback_with_another_amount_needs_a_person(self):
        intent = self._new_intent()
        self.assertEqual(self._callback(self._callback_body(intent, amount=1000))[1]['return_code'], 1)
        intent.invalidate_recordset()
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 1000))

    def test_callback_for_an_unknown_reference_is_acknowledged(self):
        intent = self._new_intent()
        self.assertEqual(self._callback(self._callback_body(intent, app_trans_id='261110_1'))[1]['return_code'], 1)

    def test_callback_after_cancel_is_recorded_as_a_mismatch(self):
        intent = self._new_intent()
        intent._cancel()
        self._callback(self._callback_body(intent))
        intent.invalidate_recordset()
        self.assertEqual(intent.state, 'mismatch')

    def test_callback_junk_and_unknown_account(self):
        url = f'/vn_pay/zalopay/{self.account.id}/callback'
        headers = {'Content-Type': 'application/json'}
        self.assertEqual(self.url_open(url, data='not json', headers=headers).status_code, 400)
        self.assertEqual(self.url_open('/vn_pay/zalopay/999999/callback', data='{}', headers=headers).status_code, 404)

    def test_route_does_not_open_a_session(self):
        from odoo.addons.pos_payment_vn_zalopay.controllers.main import ZalopayPosController
        self.assertIs(ZalopayPosController.zalopay_callback.original_routing['save_session'], False)

    def test_the_generic_webhook_refuses_zalopay(self):
        response = self.url_open(f'/vn_pay/zalopay/{self.account.id}/webhook', data='{}',
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 401)

    # --- query ----------------------------------------------------------------

    def _query(self, intent, answer):
        with patch(POST, return_value=FakeResponse(answer)) as post:
            intent._apply_query()
        intent.invalidate_recordset()
        return post.call_args

    def test_query_pays_the_intent_with_a_signed_request(self):
        intent = self._new_intent()
        call = self._query(intent, {'return_code': 1, 'amount': 2000, 'zp_trans_id': 261110000012345})
        self.assertEqual((intent.state, intent.provider_txn_id), ('paid', '261110000012345'))
        self.assertEqual(call.args[0], 'https://sb-openapi.zalopay.vn/v2/query')
        self.assertEqual(call.kwargs['data'], {
            'app_id': APP_ID, 'app_trans_id': intent.provider_ref,
            'mac': utils.sign_query(APP_ID, intent.provider_ref, KEY1)})

    def test_query_processing_or_failed_never_closes_the_intent(self):
        # A failed card can be retried on the same order within 15 minutes: only the base cron expires it.
        for answer in ({'return_code': 3}, {'return_code': 2, 'sub_return_code': -101}):
            intent = self._new_intent()
            self._query(intent, answer)
            self.assertEqual(intent.state, 'pending', answer)

    def test_query_with_another_amount_needs_a_person(self):
        intent = self._new_intent()
        self._query(intent, {'return_code': 1, 'amount': 1000, 'zp_trans_id': 1})
        self.assertEqual(intent.state, 'mismatch')

    def test_query_when_zalopay_is_down(self):
        intent = self._new_intent()
        with patch(POST, side_effect=requests.ConnectionError('down')), self.assertRaises(UserError):
            intent._apply_query()

    def test_check_connection_tells_a_working_app_from_a_refused_signature(self):
        unknown = {'return_code': 2, 'sub_return_code': -49, 'sub_return_message': 'Order not found'}
        with patch(POST, return_value=FakeResponse(unknown)) as post:
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['ok'])
        self.assertEqual(post.call_args.args[0], 'https://sb-openapi.zalopay.vn/v2/query')
        refused = {'return_code': 2, 'sub_return_code': -402, 'sub_return_message': 'Chu ky khong hop le'}
        with patch(POST, return_value=FakeResponse(refused)):
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['fail'])
        self.account.zalopay_key2 = False
        with patch(POST, return_value=FakeResponse(unknown)):
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['fail', 'ok'])

from unittest.mock import MagicMock, patch

import requests
from odoo.addons.pos_payment_vn_base.models.vn_payment_account import VnProviderDown
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

# Tests of the helpers of pos_payment_vn_base. They live here because the base module ships no provider.


@tagged('post_install', '-at_install')
class TestBaseHelpers(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'payos',
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'key',
        })

    def _answer(self, json=None, error=None, text='', status_code=200):
        response = MagicMock(text=text, status_code=status_code)
        response.json.side_effect = error
        response.json.return_value = json
        return response

    def test_http_json_returns_the_object(self):
        with patch('requests.post', return_value=self._answer({'code': '00'})) as post:
            data = self.account._vn_http_json('Prov', 'POST', 'https://x/y', json={'a': 1}, timeout=7)
        self.assertEqual(data, {'code': '00'})
        post.assert_called_once_with('https://x/y', timeout=7, json={'a': 1})

    def test_http_json_wraps_every_failure_in_a_user_error(self):
        cases = (
            {'side_effect': requests.ConnectionError('down')},
            {'return_value': self._answer(error=ValueError('html'), text='<html>')},
            {'return_value': self._answer(json=[1, 2])},  # valid JSON, not an object
            {'return_value': self._answer(json={'code': '00'}, status_code=503)},  # the body of a server error
        )
        for kwargs in cases:
            with patch('requests.get', **kwargs), self.assertRaisesRegex(UserError, 'Prov is not reachable'):
                self.account._vn_http_json('Prov', 'GET', 'https://x/y')

    def test_a_provider_that_is_down_says_why_in_words_the_cashier_understands(self):
        cases = (
            (requests.Timeout('read timed out'), 'Prov is not reachable right now (no answer within 7 s).'),
            (requests.ConnectionError('HTTPSConnectionPool(host=x): Max retries'),
             'Prov is not reachable right now (connection failed).'),
        )
        for error, message in cases:
            with patch('requests.get', side_effect=error), self.assertRaises(VnProviderDown) as caught:
                self.account._vn_http_json('Prov', 'GET', 'https://x/y', timeout=7)
            self.assertEqual(caught.exception.args[0], message)  # no host, no library error text
        with patch('requests.get', return_value=self._answer(json={'code': '00'}, status_code=502)), \
                self.assertRaises(VnProviderDown) as caught:
            self.account._vn_http_json('Prov', 'GET', 'https://x/y')
        self.assertEqual(caught.exception.args[0], 'Prov is not reachable right now (HTTP 502).')

    def test_a_client_error_is_left_to_the_adapter(self):
        # HTTP 4xx is the provider's own refusal (bad key, unknown order): the adapter reads its body.
        with patch('requests.get', return_value=self._answer(json={'code': '401'}, status_code=401)):
            self.assertEqual(self.account._vn_http_json('Prov', 'GET', 'https://x/y'), {'code': '401'})

    def test_new_reference_is_p_plus_milliseconds(self):
        with patch('odoo.addons.pos_payment_vn_base.models.vn_payment_account.time.time', return_value=1.5):
            self.assertEqual(self.account._vn_new_reference(), 'P1500')

    def test_find_by_ref_is_scoped_to_the_account(self):
        other = self.account.copy({'name': 'Store B'})
        config = self.env['pos.config'].create({'name': 'POS'})
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': config.id, 'amount': 2000, 'provider_ref': 'REF1'})
        Intent = self.env['vn.payment.intent']
        self.assertEqual(Intent._find_by_ref(self.account, 'REF1'), intent)
        self.assertFalse(Intent._find_by_ref(other, 'REF1'))
        self.assertFalse(Intent._find_by_ref(self.account, False))
        self.assertFalse(Intent._find_by_ref(self.account, 'nope'))

    def test_an_adapter_without_a_generic_webhook_rejects_it(self):
        account = self.env['vn.payment.account'].browse().new({'provider': False})
        self.assertFalse(account._verify_webhook({}, {}, b'{}'))
        self.assertIsNone(account._parse_webhook({}))

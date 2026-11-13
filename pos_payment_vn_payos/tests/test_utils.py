import hashlib
import hmac

from odoo.addons.pos_payment_vn_payos import utils
from odoo.tests import BaseCase

KEY = 'checksum-key'


def _hmac(text):
    return hmac.new(KEY.encode(), text.encode(), hashlib.sha256).hexdigest()


class TestPayosSignatures(BaseCase):

    def test_payment_request_string_is_alphabetical(self):
        signature = utils.sign_payment_request(
            2000, 'https://x/cancel', 'POS1', 123, 'https://x/return', KEY)
        self.assertEqual(signature, _hmac(
            'amount=2000&cancelUrl=https://x/cancel&description=POS1&orderCode=123&returnUrl=https://x/return'))

    def test_webhook_keys_sorted_and_null_is_empty(self):
        data = {'orderCode': 123, 'amount': 2000, 'description': None, 'code': '00'}
        self.assertEqual(
            utils.sign_webhook_data(data, KEY),
            _hmac('amount=2000&code=00&description=&orderCode=123'))

    def test_webhook_null_strings_are_empty(self):
        self.assertEqual(
            utils.sign_webhook_data({'a': 'null', 'b': 'undefined'}, KEY), _hmac('a=&b='))

    def test_webhook_nested_values_are_json_with_sorted_keys(self):
        data = {'items': [{'b': 1, 'a': 2}]}
        self.assertEqual(utils.sign_webhook_data(data, KEY), _hmac('items=[{"a":2,"b":1}]'))

    def test_verify_accepts_a_good_signature_and_rejects_tampering(self):
        data = {'orderCode': 123, 'amount': 2000}
        payload = {'data': data, 'signature': utils.sign_webhook_data(data, KEY)}
        self.assertTrue(utils.verify_webhook(payload, KEY))
        self.assertFalse(utils.verify_webhook({**payload, 'data': {**data, 'amount': 1}}, KEY))
        self.assertFalse(utils.verify_webhook([], KEY))
        self.assertFalse(utils.verify_webhook(payload, 'another-key'))

    def test_verify_rejects_malformed_payloads(self):
        self.assertFalse(utils.verify_webhook({}, KEY))
        self.assertFalse(utils.verify_webhook({'data': {}, 'signature': None}, KEY))
        self.assertFalse(utils.verify_webhook({'data': {}, 'signature': 'x'}, ''))

    def test_verify_refuses_non_ascii_text_and_a_lone_surrogate_without_raising(self):
        # JSON allows both; `hmac.compare_digest` raises TypeError on non-ASCII text, `str.encode()` on a surrogate.
        self.assertFalse(utils.verify_webhook({'data': {'orderCode': 123}, 'signature': 'đ'}, KEY))
        self.assertFalse(utils.verify_webhook({'data': {'orderCode': '\ud800'}, 'signature': 'x'}, KEY))

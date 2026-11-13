
from odoo.addons.pos_payment_vn_momo import utils
from odoo.tests import BaseCase

ACCESS_KEY, SECRET = 'F8BBA842ECF85', 'K951B6PE1waDMi640xX08PD3vg6EkVlz'
CREATE = {
    'partnerCode': 'MOMO', 'requestId': 'r1', 'amount': '50000', 'orderId': 'o1', 'orderInfo': 'pay with MoMo',
    'redirectUrl': 'https://x/r', 'ipnUrl': 'https://x/ipn', 'requestType': 'captureWallet', 'extraData': '',
}
# Computed with `openssl dgst -sha256 -hmac` over the strings of MoMo's sample code, not with this code.
CREATE_HASH = '01cff67881e79714a2067d2889cd078d1292e9e94b7a6a31b3eeb7125bc661a4'
QUERY_HASH = '760eb1c5a7842a14380c23d40e391f3e6f2333c9660e77ffe82ab0242cd43633'
REFUND_HASH = '2efcf1285736938096271f4039289bbfb8d481a12622e7e6b4e919953c379625'
RESULT_HASH = '09b15ec5799624cb67811326911dfdf10d431615c236d0dd30cc0ecce9917bf1'
RESULT = {
    'partnerCode': 'MOMO', 'orderId': 'o1', 'requestId': 'r1', 'amount': 50000, 'orderInfo': 'pay with MoMo',
    'orderType': 'momo_wallet', 'transId': 4088878653, 'resultCode': 0, 'message': 'Successful.',
    'payType': 'qr', 'responseTime': 1762574400000, 'extraData': '',
}


class TestMomoSignatures(BaseCase):

    def test_create_request_signature(self):
        self.assertEqual(utils.sign_create(CREATE, ACCESS_KEY, SECRET), CREATE_HASH)

    def test_extra_fields_are_not_signed(self):
        self.assertEqual(utils.sign_create({**CREATE, 'lang': 'vi', 'signature': 'x'}, ACCESS_KEY, SECRET), CREATE_HASH)

    def test_query_signature_field_order(self):
        body = {'partnerCode': 'MOMO', 'requestId': 'r1', 'orderId': 'o1', 'lang': 'vi'}
        self.assertEqual(utils.sign_query(body, ACCESS_KEY, SECRET), QUERY_HASH)

    def test_refund_signature_field_order(self):
        body = {
            'partnerCode': 'MOMO', 'requestId': 'r2', 'orderId': 'R1', 'amount': 50000, 'transId': 4088878653,
            'lang': 'vi', 'description': 'Hoan tien',
        }
        self.assertEqual(utils.sign_refund(body, ACCESS_KEY, SECRET), REFUND_HASH)

    def test_result_signature_field_order(self):
        self.assertEqual(utils.sign_result(RESULT, ACCESS_KEY, SECRET), RESULT_HASH)

    def test_verify_result(self):
        signed = {**RESULT, 'signature': utils.sign_result(RESULT, ACCESS_KEY, SECRET)}
        self.assertTrue(utils.verify_result(signed, ACCESS_KEY, SECRET))
        # A return URL carries every value as text.
        self.assertTrue(utils.verify_result({k: str(v) for k, v in signed.items()}, ACCESS_KEY, SECRET))
        self.assertTrue(utils.verify_result({**signed, 'signature': signed['signature'].upper()}, ACCESS_KEY, SECRET))

    def test_verify_refuses_a_changed_field_a_missing_signature_and_a_missing_key(self):
        signed = {**RESULT, 'signature': utils.sign_result(RESULT, ACCESS_KEY, SECRET)}
        self.assertFalse(utils.verify_result({**signed, 'amount': 1}, ACCESS_KEY, SECRET))
        self.assertFalse(utils.verify_result(RESULT, ACCESS_KEY, SECRET))
        self.assertFalse(utils.verify_result(signed, ACCESS_KEY, ''))
        self.assertFalse(utils.verify_result(signed, '', SECRET))
        self.assertFalse(utils.verify_result({**signed, 'signature': None}, ACCESS_KEY, SECRET))

    def test_verify_refuses_non_ascii_text_and_a_lone_surrogate_without_raising(self):
        # JSON allows both; `hmac.compare_digest` raises TypeError on non-ASCII text, `str.encode()` on a surrogate.
        self.assertFalse(utils.verify_result({**RESULT, 'signature': 'đ'}, ACCESS_KEY, SECRET))
        self.assertFalse(utils.verify_result({**RESULT, 'orderInfo': '\ud800', 'signature': 'x'}, ACCESS_KEY, SECRET))

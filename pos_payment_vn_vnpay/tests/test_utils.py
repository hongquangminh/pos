from datetime import datetime

from odoo.addons.pos_payment_vn_vnpay import utils
from odoo.tests import BaseCase

SECRET = 'SECRETKEY123'
PAY_PARAMS = {
    'vnp_Version': '2.1.0', 'vnp_Command': 'pay', 'vnp_TmnCode': 'TESTTMN1', 'vnp_Amount': 2000000,
    'vnp_CurrCode': 'VND', 'vnp_TxnRef': '1762574400123456', 'vnp_OrderInfo': 'Thanh toan don hang S00129',
    'vnp_OrderType': 'other', 'vnp_Locale': 'vn', 'vnp_ReturnUrl': 'https://odoo.example.com/payment/vnpay/return',
    'vnp_IpAddr': '127.0.0.1', 'vnp_CreateDate': '20261110120000', 'vnp_ExpireDate': '20261110123000',
}
# Computed with `openssl dgst -sha512 -hmac` over the strings of the VNPay specification, not with this code.
PAY_HASH = ('4c1fe345b115561444d6c0166500bbd9e44325afc4f8ade6070ea7a5ca8d32e9'
            'fab5c86ffafa96f9a406ad8242abfe9f92b102f3b81c5409f991bdd22448b544')
QUERY_HASH = ('42ff0187cc43ef94d2d31a8181b42187ed7b8649f7b14d150652cf9102697cda'
              '143ed54b82d4b692b588d680be343f0c716989c5f6e4e52466ef8ea5b3724f28')
REFUND_HASH = ('b6226dc16e3edff3efb9cd0a2f44cfc9306d29c3dbbcd90338a74ea92a9656c7'
               '7921ec67ac6fd5469d77271cce72307a6ed8e5a22e2f0f9490ccf1998f02dabb')
REFUND_RESPONSE_HASH = ('a3306c38efc4e9a93b505195d92538f5906637f95b4890164d511126ff21bfcb'
                        '122ce05a5f29601ec1cf816f48993a2e075f1f54b2978c29d710b2ab238de94b')
RESPONSE_HASH = ('1bcd339d4c3c065b5dd1a4d12f3ce41f5f1ec772a789594d87acabfa2e472e1e'
                 'e9e16ca806d0d502c27542bc2050cd5d328f77bfce778481fc95dc07d0cb7f62')


class TestVnpaySignatures(BaseCase):

    def test_query_string_is_sorted_and_url_encoded(self):
        self.assertEqual(
            utils.to_query(PAY_PARAMS),
            'vnp_Amount=2000000&vnp_Command=pay&vnp_CreateDate=20261110120000&vnp_CurrCode=VND'
            '&vnp_ExpireDate=20261110123000&vnp_IpAddr=127.0.0.1&vnp_Locale=vn'
            '&vnp_OrderInfo=Thanh+toan+don+hang+S00129&vnp_OrderType=other'
            '&vnp_ReturnUrl=https%3A%2F%2Fodoo.example.com%2Fpayment%2Fvnpay%2Freturn'
            '&vnp_TmnCode=TESTTMN1&vnp_TxnRef=1762574400123456&vnp_Version=2.1.0')

    def test_payment_request_hash(self):
        self.assertEqual(utils.sign(PAY_PARAMS, SECRET), PAY_HASH)

    def test_hash_fields_and_empty_values_are_not_signed(self):
        extra = {**PAY_PARAMS, 'vnp_SecureHash': 'x', 'vnp_SecureHashType': 'HmacSHA512', 'vnp_BankCode': ''}
        self.assertEqual(utils.sign(extra, SECRET), PAY_HASH)

    def test_verify_accepts_upper_case_and_refuses_the_rest(self):
        self.assertTrue(utils.verify({**PAY_PARAMS, 'vnp_SecureHash': PAY_HASH}, SECRET))
        self.assertTrue(utils.verify({**PAY_PARAMS, 'vnp_SecureHash': PAY_HASH.upper()}, SECRET))
        self.assertFalse(utils.verify({**PAY_PARAMS, 'vnp_SecureHash': PAY_HASH}, 'other'))
        self.assertFalse(utils.verify({**PAY_PARAMS, 'vnp_SecureHash': PAY_HASH, 'vnp_Amount': 1}, SECRET))
        self.assertFalse(utils.verify(PAY_PARAMS, SECRET))
        self.assertFalse(utils.verify({**PAY_PARAMS, 'vnp_SecureHash': PAY_HASH}, ''))

    def test_query_request_hash_is_pipe_joined(self):
        self.assertEqual(utils.sign_query_request(
            'REQ1', '2.1.0', 'TESTTMN1', '1762574400123456', '20261110120000', '20261110120500', '127.0.0.1',
            'Thanh toan don hang S00129', SECRET), QUERY_HASH)

    def test_query_response_hash(self):
        data = {
            'vnp_ResponseId': 'RESP1', 'vnp_Command': 'querydr', 'vnp_ResponseCode': '00', 'vnp_Message': 'Success',
            'vnp_TxnRef': '1762574400123456', 'vnp_Amount': '2000000', 'vnp_BankCode': 'NCB',
            'vnp_PayDate': '20261110120130', 'vnp_TransactionNo': '14123456', 'vnp_TransactionType': '01',
            'vnp_TransactionStatus': '00', 'vnp_OrderInfo': 'Thanh toan don hang S00129',
            'vnp_SecureHash': RESPONSE_HASH,
        }
        self.assertTrue(utils.verify_query_response(data, 'TESTTMN1', SECRET))
        self.assertFalse(utils.verify_query_response({**data, 'vnp_Amount': '1'}, 'TESTTMN1', SECRET))

    def test_dates_are_gmt_plus_7(self):
        self.assertEqual(utils.vn_date(datetime(2026, 11, 10, 22, 30, 5)), '20261111053005')

    def test_order_info_is_plain_ascii(self):
        self.assertEqual(utils.order_info("Thanh toán INV/2026/0001 #1"), 'Thanh ton INV20260001 1')

    def test_refund_request_hash_is_pipe_joined(self):
        self.assertEqual(utils.sign_refund_request(
            'REQ2', '2.1.0', 'TESTTMN1', '03', '1762574400123456', 1000000, '0', '20261110120000', 'Nguyen Van A',
            '20261110130000', '127.0.0.1', 'Hoan tien S00129', SECRET), REFUND_HASH)

    def test_refund_response_hash(self):
        data = {
            'vnp_ResponseId': 'RESP2', 'vnp_Command': 'refund', 'vnp_ResponseCode': '00',
            'vnp_Message': 'Refund Success', 'vnp_TxnRef': '1762574400123456', 'vnp_Amount': '1000000',
            'vnp_BankCode': 'NCB', 'vnp_PayDate': '20261110120130', 'vnp_TransactionNo': '14123456',
            'vnp_TransactionType': '03', 'vnp_TransactionStatus': '05', 'vnp_OrderInfo': 'Hoan tien S00129',
            'vnp_SecureHash': REFUND_RESPONSE_HASH,
        }
        self.assertTrue(utils.verify_refund_response(data, 'TESTTMN1', SECRET))
        self.assertFalse(utils.verify_refund_response({**data, 'vnp_Amount': '1'}, 'TESTTMN1', SECRET))
        self.assertFalse(utils.verify_refund_response({**data, 'vnp_SecureHash': None}, 'TESTTMN1', SECRET))

    def test_verify_refuses_non_ascii_text_and_a_lone_surrogate_without_raising(self):
        # JSON allows both; `hmac.compare_digest` raises TypeError on non-ASCII text, `str.encode()` on a surrogate.
        self.assertFalse(utils.verify({**PAY_PARAMS, 'vnp_SecureHash': 'đ'}, SECRET))
        for verify in (utils.verify_query_response, utils.verify_refund_response):
            self.assertFalse(verify({'vnp_SecureHash': 'đ'}, 'TESTTMN1', SECRET))
            self.assertFalse(verify({'vnp_TxnRef': '\ud800', 'vnp_SecureHash': 'x'}, 'TESTTMN1', SECRET))

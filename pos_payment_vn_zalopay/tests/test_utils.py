from datetime import datetime

from odoo.addons.pos_payment_vn_zalopay import utils
from odoo.tests import BaseCase

# Computed with `openssl dgst -sha256 -hmac` over the strings of the ZaloPay specification, not with this code.
CREATE_MAC = 'b4191a8e93b17f4dd7704f146d8f978bf3355acd333d12d9ce2b53d023fa342f'
QUERY_MAC = '12bbde25ae50d3ee538b7aa1e3792070fef57914f2467612d7e3cdbc8676c58d'
CALLBACK_MAC = '8db8809eeefe9a9bae451d15be788a073da25169492bd7a039b6c8cd00a3b5eb'
REDIRECT_CHECKSUM = '372bcddba5093d3f56f79701193b6fc4ac103f8053c0aff228d9b6ebabb80171'
REDIRECT = {'appid': '2553', 'apptransid': '230210_9', 'pmcid': '38', 'bankcode': '', 'amount': '1000',
            'discountamount': '0', 'status': '1'}

REFUND_MAC = '9a8a735a60b0c273b3005cabed3d0978f1ebf4dfc066650ad4d32abf6b4c3ba6'
QUERY_REFUND_MAC = 'b8d351a9915d679f7fe95c0a28e785fcc6ef9a619a535706815a31eb9bdeb4af'


class TestZalopaySignatures(BaseCase):

    def test_create_mac(self):
        self.assertEqual(
            utils.sign_create(1, '230210_9', 'u', 1000, 1675995274797, '{}', '[]', 'k1'), CREATE_MAC)

    def test_query_mac(self):
        self.assertEqual(utils.sign_query(1, '230210_9', 'k1'), QUERY_MAC)

    def test_callback_mac(self):
        data = '{"app_trans_id":"x"}'
        self.assertTrue(utils.verify_callback(data, CALLBACK_MAC, 'k2'))
        self.assertTrue(utils.verify_callback(data, CALLBACK_MAC.upper(), 'k2'))
        self.assertFalse(utils.verify_callback(data + ' ', CALLBACK_MAC, 'k2'))
        self.assertFalse(utils.verify_callback(data, CALLBACK_MAC, 'other'))
        self.assertFalse(utils.verify_callback(data, CALLBACK_MAC, ''))
        self.assertFalse(utils.verify_callback(None, CALLBACK_MAC, 'k2'))
        self.assertFalse(utils.verify_callback(data, None, 'k2'))

    def test_redirect_checksum(self):
        self.assertEqual(utils.sign_redirect(REDIRECT, 'k2'), REDIRECT_CHECKSUM)
        self.assertTrue(utils.verify_redirect({**REDIRECT, 'checksum': REDIRECT_CHECKSUM}, 'k2'))
        self.assertFalse(utils.verify_redirect({**REDIRECT, 'checksum': REDIRECT_CHECKSUM, 'status': '2'}, 'k2'))
        self.assertFalse(utils.verify_redirect(REDIRECT, 'k2'))

    def test_vn_day_is_gmt_plus_7(self):
        self.assertEqual(utils.vn_day(datetime(2026, 11, 10, 16, 59)), '261110')
        self.assertEqual(utils.vn_day(datetime(2026, 11, 10, 17, 0)), '261111')

    def test_refund_macs(self):
        self.assertEqual(
            utils.sign_refund('2553', '261110000012345', 20000, 'Hoan tien S1', 1762574400123, 'key-one'), REFUND_MAC)
        self.assertEqual(utils.sign_query_refund('2553', '261110_2553_1', 1762574400123, 'key-one'), QUERY_REFUND_MAC)

    def test_verify_refuses_non_ascii_text_and_a_lone_surrogate_without_raising(self):
        # JSON allows both; `hmac.compare_digest` raises TypeError on non-ASCII text, `str.encode()` on a surrogate.
        self.assertFalse(utils.verify_callback('{}', 'đ', 'k2'))
        self.assertFalse(utils.verify_callback('\ud800', CALLBACK_MAC, 'k2'))
        self.assertFalse(utils.verify_redirect({**REDIRECT, 'checksum': 'đ'}, 'k2'))

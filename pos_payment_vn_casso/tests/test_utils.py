import hashlib
import hmac

from odoo.addons.pos_payment_vn_casso import utils
from odoo.tests import BaseCase

# Sample published by Casso (github.com/CassoHQ/casso-webhook-v2-verify-signature), used as the reference vector.
SECRET = 'mgExMrjj4i7a1p8Cs6LmFbpCd8lbw4sSX4LZXPag7TKazeIogtR90tvWYTkwQbvs'
HEADER = ('t=1727948258788,v1=ed0a4bd2e826d5cb69988cdb141e6c1a080e21f3b57eb72cd78192220042b9e7dde0868fc667faea8e22'
          '4900fa7904e7c88dfa098032fb2d6b6996856e8b7ff3')
PAYLOAD = {
    'error': 0,
    'data': {
        'id': 0, 'reference': 'MA_GIAO_DICH_THU_NGHIEM', 'description': 'giao dich thu nghiem', 'amount': 599000,
        'runningBalance': 25000000, 'transactionDateTime': '2024-10-03 15:06:37', 'accountNumber': '88888888',
        'bankName': 'VPBank', 'bankAbbreviation': 'VPB', 'virtualAccountNumber': '', 'virtualAccountName': '',
        'counterAccountName': 'NGUYEN VAN A', 'counterAccountNumber': '8888888888',
        'counterAccountBankId': '970415', 'counterAccountBankName': 'VietinBank',
    },
}


class TestCassoUtils(BaseCase):

    def test_signature_matches_the_casso_reference_vector(self):
        self.assertTrue(utils.verify_casso_signature(SECRET, HEADER, PAYLOAD))

    def test_key_order_of_the_received_json_does_not_matter(self):
        shuffled = {'data': dict(reversed(list(PAYLOAD['data'].items()))), 'error': 0}
        self.assertTrue(utils.verify_casso_signature(SECRET, HEADER, shuffled))

    def test_tampered_payload_secret_or_header_fail(self):
        tampered = {**PAYLOAD, 'data': {**PAYLOAD['data'], 'amount': 1}}
        self.assertFalse(utils.verify_casso_signature(SECRET, HEADER, tampered))
        self.assertFalse(utils.verify_casso_signature('other', HEADER, PAYLOAD))
        self.assertFalse(utils.verify_casso_signature(SECRET, HEADER.replace('t=1727948258788', 't=1'), PAYLOAD))

    def test_missing_secret_or_malformed_header_fail_closed(self):
        for secret, header in ((False, HEADER), (SECRET, None), (SECRET, ''), (SECRET, 'garbage'),
                               (SECRET, 't=1727948258788'), (SECRET, 'v1=abcd')):
            self.assertFalse(utils.verify_casso_signature(secret, header, PAYLOAD), (secret, header))
        self.assertFalse(utils.verify_casso_signature(SECRET, HEADER, [PAYLOAD]))

    def test_non_ascii_text_is_signed_unescaped_like_javascript(self):
        message = '1.{"data":{"description":"Nguyễn Văn A"},"error":0}'
        expected = hmac.new(b'k', message.encode(), hashlib.sha512).hexdigest()
        payload = {'error': 0, 'data': {'description': 'Nguyễn Văn A'}}
        self.assertEqual(utils.casso_signature('k', '1', payload), expected)

    def test_payment_code_helpers(self):
        self.assertRegex(utils.new_code('POS'), r'^POS[A-HJ-NP-Z2-9]{8}$')
        self.assertEqual(utils.find_codes('POS', 'FT24 pos-abcd 2345 chuyen tien'), ['POSABCD2345'])
        self.assertEqual(utils.find_codes('POS', 'DH12345678', 'POSABC', None), [])
        # Prefix `MB`, memo of an MB Bank transfer: `MBVCB` + the bank's number comes before our code.
        self.assertEqual(utils.find_codes('MB', 'MBVCB.7712345678.MBK7Q2M9XW.chuyen tien'), ['MBK7Q2M9XW'])
        self.assertEqual(utils.find_codes('MB', 'MBVCB.NNNNNNNN.MBK7Q2M9XW'), ['MBVCBNNNNN', 'MBK7Q2M9XW'])

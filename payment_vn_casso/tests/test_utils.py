
from odoo.addons.payment_vn_casso import utils
from odoo.tests import BaseCase


def _tlv(payload):
    """Parse a flat EMV TLV string into {tag: value}."""
    result = {}
    while payload:
        tag, length = payload[:2], int(payload[2:4])
        result[tag], payload = payload[4:4 + length], payload[4 + length:]
    return result


class TestCassoUtils(BaseCase):

    def test_crc16_ccitt_false_check_value(self):
        self.assertEqual(utils.crc16_ccitt('123456789'), '29B1')

    def test_vietqr_payload_is_well_formed(self):
        qr = utils.build_vietqr('970436', '0011001234567', 2000, 'POSABCD2345')
        self.assertEqual(qr[-4:], utils.crc16_ccitt(qr[:-4]))
        top = _tlv(qr)
        self.assertEqual((top['01'], top['53'], top['54'], top['58']), ('12', '704', '2000', 'VN'))
        self.assertEqual(_tlv(top['62']), {'08': 'POSABCD2345'})
        merchant = _tlv(top['38'])
        self.assertEqual((merchant['00'], merchant['02']), ('A000000727', 'QRIBFTTA'))
        self.assertEqual(_tlv(merchant['01']), {'00': '970436', '01': '0011001234567'})

    def test_new_code_has_prefix_and_fixed_length(self):
        code = utils.new_code('POS')
        self.assertRegex(code, r'^POS[A-HJ-NP-Z2-9]{8}$')
        self.assertNotEqual(code, utils.new_code('POS'))

    def test_find_codes_survives_what_banks_do_to_the_memo(self):
        for text in ('POSABCD2345', 'posabcd2345 chuyen tien', 'FT24 POS-ABCD 2345', 'x POSABCD2345FT2400'):
            self.assertEqual(utils.find_codes('POS', text), ['POSABCD2345'], text)

    def test_find_codes_lists_the_texts_in_order(self):
        self.assertEqual(
            utils.find_codes('POS', None, 'nothing', 'POSAAAA2222', 'POSBBBB3333'), ['POSAAAA2222', 'POSBBBB3333'])

    def test_find_codes_finds_our_code_after_a_bank_tag_that_looks_like_the_prefix(self):
        # Prefix `MB`, memo of an MB Bank transfer: `MBVCB` + the bank's number comes before our code.
        self.assertEqual(utils.find_codes('MB', 'MBVCB.7712345678.MBK7Q2M9XW.chuyen tien'), ['MBK7Q2M9XW'])
        self.assertEqual(utils.find_codes('MB', 'MBVCB.NNNNNNNN.MBK7Q2M9XW'), ['MBVCBNNNNN', 'MBK7Q2M9XW'])

    def test_find_codes_ignores_other_prefixes_and_short_codes(self):
        self.assertEqual(utils.find_codes('POS', 'DH12345678', 'POSABC', None, ''), [])

    def test_to_vn_date_is_the_vietnam_calendar_day(self):
        from datetime import datetime
        self.assertEqual(utils.to_vn_date(datetime(2026, 11, 9, 20, 30, 5)), '2026-11-10')
        self.assertEqual(utils.to_vn_date(datetime(2026, 11, 9, 16, 59, 59)), '2026-11-09')

    def test_signature_matches_the_casso_reference_vector(self):
        # Sample published by Casso (github.com/CassoHQ/casso-webhook-v2-verify-signature).
        secret = 'mgExMrjj4i7a1p8Cs6LmFbpCd8lbw4sSX4LZXPag7TKazeIogtR90tvWYTkwQbvs'
        header = ('t=1727948258788,v1=ed0a4bd2e826d5cb69988cdb141e6c1a080e21f3b57eb72cd78192220042b9e7dde0868fc667'
                  'faea8e224900fa7904e7c88dfa098032fb2d6b6996856e8b7ff3')
        payload = {'error': 0, 'data': {
            'id': 0, 'reference': 'MA_GIAO_DICH_THU_NGHIEM', 'description': 'giao dich thu nghiem',
            'amount': 599000, 'runningBalance': 25000000, 'transactionDateTime': '2024-10-03 15:06:37',
            'accountNumber': '88888888', 'bankName': 'VPBank', 'bankAbbreviation': 'VPB',
            'virtualAccountNumber': '', 'virtualAccountName': '', 'counterAccountName': 'NGUYEN VAN A',
            'counterAccountNumber': '8888888888', 'counterAccountBankId': '970415',
            'counterAccountBankName': 'VietinBank',
        }}
        self.assertTrue(utils.verify_casso_signature(secret, header, payload))
        self.assertFalse(utils.verify_casso_signature(secret, header, {**payload, 'error': 1}))
        self.assertFalse(utils.verify_casso_signature('', header, payload))
        self.assertFalse(utils.verify_casso_signature(secret, 'garbage', payload))
        self.assertFalse(utils.verify_casso_signature(secret, header, [payload]))

    def test_non_ascii_text_is_signed_unescaped_like_javascript(self):
        import hashlib
        import hmac
        message = '1.{"data":{"description":"Nguyễn Văn A"},"error":0}'
        expected = hmac.new(b'k', message.encode(), hashlib.sha512).hexdigest()
        self.assertEqual(
            utils.casso_signature('k', '1', {'error': 0, 'data': {'description': 'Nguyễn Văn A'}}), expected)

    def test_verify_refuses_a_lone_surrogate_without_raising(self):
        # JSON allows it and `str.encode()` raises on it: the signature just does not match.
        self.assertFalse(utils.verify_casso_signature('k', 't=1,v1=đ', {'error': 0}))
        self.assertFalse(utils.verify_casso_signature('k', 't=1,v1=abc', {'error': 0, 'data': {'x': '\ud800'}}))

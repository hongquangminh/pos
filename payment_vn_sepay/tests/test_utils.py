
from odoo.addons.payment_vn_sepay import utils
from odoo.tests import BaseCase


def _tlv(payload):
    """Parse a flat EMV TLV string into {tag: value}."""
    result = {}
    while payload:
        tag, length = payload[:2], int(payload[2:4])
        result[tag], payload = payload[4:4 + length], payload[4 + length:]
    return result


class TestSepayUtils(BaseCase):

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

    def test_to_vn_time_is_utc_plus_seven(self):
        from datetime import datetime
        self.assertEqual(utils.to_vn_time(datetime(2026, 11, 9, 20, 30, 5)), '2026-11-10 03:30:05')

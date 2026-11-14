import re

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError


@tagged('post_install', '-at_install')
class TestVnBankList(TransactionCase):

    def setUp(self):
        super().setUp()
        self.banks = self.env['vn.bank'].search([])

    def test_every_bank_has_a_unique_six_digit_bin(self):
        # The BIN goes in the NAPAS slot of the VietQR payload.
        bins = self.banks.mapped('bic')
        self.assertGreaterEqual(len(bins), 50)
        self.assertEqual(len(bins), len(set(bins)))
        for bic in bins:
            self.assertTrue(re.fullmatch(r'\d{6}', bic), bic)

    def test_main_banks(self):
        for xmlid, bin_ in (('bank_970436', '970436'), ('bank_970415', '970415'), ('bank_970422', '970422')):
            self.assertEqual(self.env.ref(f'l10n_vn_bank_list.{xmlid}').bic, bin_)
        self.assertEqual(self.env.ref('l10n_vn_bank_list.bank_970436').name, 'Vietcombank')

    @mute_logger('odoo.sql_db')
    def test_a_bank_needs_a_six_digit_unique_bin(self):
        with self.assertRaises(ValidationError):
            self.env['vn.bank'].create({'name': 'Foreign', 'bic': 'VCBVVNVX'})
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env['vn.bank'].create({'name': 'Duplicate', 'bic': '970436'})

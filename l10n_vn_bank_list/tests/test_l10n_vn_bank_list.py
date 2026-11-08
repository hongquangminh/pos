import re

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestVnBankList(TransactionCase):

    def setUp(self):
        super().setUp()
        self.banks = self.env['res.bank'].search([('country.code', '=', 'VN'), ('bic', '!=', False)])

    def test_every_bank_has_a_unique_six_digit_bin(self):
        # Odoo's l10n_vn puts res.bank.bic in the NAPAS slot of the VietQR payload, so it must be the BIN.
        bins = self.banks.mapped('bic')
        self.assertGreaterEqual(len(bins), 50)
        self.assertEqual(len(bins), len(set(bins)))
        for bic in bins:
            self.assertTrue(re.fullmatch(r'\d{6}', bic), bic)

    def test_main_banks(self):
        for xmlid, bin_ in (('bank_970436', '970436'), ('bank_970415', '970415'), ('bank_970422', '970422')):
            bank = self.env.ref(f'l10n_vn_bank_list.{xmlid}')
            self.assertEqual((bank.bic, bank.country.code), (bin_, 'VN'))
        self.assertEqual(self.env.ref('l10n_vn_bank_list.bank_970436').name, 'Vietcombank')

    def test_bank_account_exposes_bin_as_bic(self):
        # What account_qr_code_emv / l10n_vn read when building the QR.
        acc = self.env['res.partner.bank'].create({
            'acc_number': '0123456789',
            'partner_id': self.env.company.partner_id.id,
            'bank_id': self.env.ref('l10n_vn_bank_list.bank_970436').id,
        })
        self.assertEqual(acc.bank_bic, '970436')

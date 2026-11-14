from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestLogo(TransactionCase):

    def test_the_method_shows_the_zalopay_logo(self):
        account = self.env['vn.payment.account'].create({'name': 'Store A', 'provider': 'zalopay'})
        self.assertTrue(account._vn_logo())
        method = self.env['pos.payment.method'].create({
            'name': 'QR', 'use_payment_terminal': 'vn_qr', 'vn_payment_account_id': account.id})
        self.assertTrue(method.image)

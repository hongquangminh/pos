from unittest.mock import MagicMock, patch

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.exceptions import UserError
from odoo.tests import tagged

# Browser tours of pos_payment_vn_base (static/tests/tours/vn_qr_tour.js). They live here because the base ships
# no provider: PayOS is the adapter every install has, and only its HTTP layer is mocked.

CHECKSUM_KEY = 'checksum-key'  # the tour signs its webhook with the same key


@tagged('post_install', '-at_install')
class TestBaseQrTours(TestPointOfSaleHttpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        vnd = cls.env.ref('base.VND')
        vnd.active = True
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Tour store', 'provider': 'payos',
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': CHECKSUM_KEY,
        })
        method = cls.env['pos.payment.method'].create({
            'name': 'QR Pay', 'payment_provider': 'vn_qr', 'payment_method_type': 'external_qr', 'type': 'bank',
            'journal_id': cls.env['account.journal'].create({'name': 'VN Bank', 'type': 'bank', 'code': 'VNQB'}).id,
            'vn_payment_account_id': cls.account.id,
        })
        cls.main_pos_config.write({'payment_method_ids': [(4, method.id)]})
        # The shop is in dong while the test company is not: no pricelist, so core does not compare currencies.
        cls.main_pos_config.use_pricelist = False
        cls.main_pos_config.currency_id = vnd
        cls.env['product.template'].create({
            'name': 'QR Coffee', 'available_in_pos': True, 'list_price': 2000, 'taxes_id': False,
        })

    def setUp(self):
        super().setUp()
        # What PayOS answers: the cancel call and the status query.
        self.cancel_refused = False
        self.paid = 0
        self.status = 'PENDING'

        def fake_request(account, method, path, payload=None):
            if method == 'POST' and path == '/v2/payment-requests':
                return {'checkoutUrl': 'https://pay.test/checkout', 'qrCode': '00020101021238570010A000000727'}
            if path.endswith('/cancel'):
                if self.cancel_refused:
                    raise UserError('refused')
                return {}
            return {'status': self.status, 'amountPaid': self.paid}

        self.patch(self.env.registry['vn.payment.account'], '_payos_request', fake_request)

    def _tour(self, name, **kwargs):
        self.start_pos_tour(name, cookies={'vn_account': str(self.account.id)}, **kwargs)

    def _intents(self):
        return self.env['vn.payment.intent'].search([('account_id', '=', self.account.id)], order='id')

    def test_paid_by_webhook(self):
        clock = MagicMock()
        clock.time.return_value = 1762000000.0  # the order code the tour signs: 1762000000000
        with patch('odoo.addons.pos_payment_vn_payos.models.vn_payment_account.time', clock):
            self._tour('vn_qr_paid_by_webhook')
        intent = self._intents()
        self.assertEqual((intent.state, intent.provider_txn_id, intent.paid_amount), ('paid', 'TXN-TOUR', 2000))
        self.assertEqual(self.env['pos.order'].search_count([('amount_total', '=', 2000)]), 1)

    def test_check_status_button(self):
        self.status, self.paid = 'PAID', 2000
        self._tour('vn_qr_check_status')
        self.assertEqual(self._intents().mapped('state'), ['paid'])

    def test_cancel_and_retry(self):
        self.status, self.paid = 'PAID', 2000  # only the last "Check payment status" reads it
        self._tour('vn_qr_cancel_and_retry')
        # The cancel button and the close button each closed their own QR; the third one was paid.
        self.assertEqual(self._intents().mapped('state'), ['cancelled', 'cancelled', 'paid'])

    def test_cancel_after_customer_paid(self):
        self.cancel_refused, self.status, self.paid = True, 'PAID', 2000
        self._tour('vn_qr_cancel_after_customer_paid')
        self.assertEqual(self._intents().mapped('state'), ['paid'])

    def test_amount_mismatch_is_shown_to_the_cashier(self):
        self.status, self.paid = 'PAID', 1500
        self._tour('vn_qr_amount_mismatch')
        intent = self._intents()
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 1500))

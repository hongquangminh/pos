from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tests.common import new_test_user

# Tests of the quick setup wizard of pos_payment_vn_base (see test_base_pos_rpc.py for why they live here).


@tagged('post_install', '-at_install')
class TestBaseSetup(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('base.VND').active = True
        cls.journal = cls.env['account.journal'].search(
            [('company_id', '=', cls.env.company.id), ('type', '=', 'bank')], limit=1) \
            or cls.env['account.journal'].create({'name': 'Test Bank', 'type': 'bank', 'code': 'TBNK'})

    def _setup(self, **vals):
        return self.env['vn.payment.setup'].create({'provider': 'payos', 'name': 'Store A', **vals})

    def test_new_store_creates_account_method_and_pos(self):
        wizard = self._setup()
        self.assertEqual(wizard.journal_id, self.journal)
        self.assertEqual(wizard.method_name, 'PayOS QR')
        action = wizard.action_setup()
        account = self.env['vn.payment.account'].search([('name', '=', 'Store A')])
        method = self.env['pos.payment.method'].search([('vn_payment_account_id', '=', account.id)])
        config = self.env['pos.config'].search([('name', '=', 'Store A')])
        self.assertEqual(account.provider, 'payos')
        self.assertEqual((method.use_payment_terminal, method.payment_method_type), ('vn_qr', 'terminal'))
        self.assertEqual(method.journal_id, self.journal)
        self.assertTrue(method.outstanding_account_id)
        self.assertIn(method, config.payment_method_ids)
        # The next screen is the new account: that is where the provider keys go.
        self.assertEqual(action['params']['next']['res_model'], 'vn.payment.account')
        self.assertEqual(action['params']['next']['res_id'], account.id)

    def test_new_pos_does_not_get_the_qr_methods_of_other_stores(self):
        self._setup().action_setup()
        self._setup(name='Store B').action_setup()
        config = self.env['pos.config'].search([('name', '=', 'Store B')])
        account = self.env['vn.payment.account'].search([('name', '=', 'Store B')])
        qr_methods = config.payment_method_ids.filtered(lambda m: m.use_payment_terminal == 'vn_qr')
        self.assertEqual(qr_methods.vn_payment_account_id, account)

    def test_existing_account_goes_to_another_pos_with_the_same_method(self):
        first = self._setup()
        first.action_setup()
        account = self.env['vn.payment.account'].search([('name', '=', 'Store A')])
        method = self.env['pos.payment.method'].search([('vn_payment_account_id', '=', account.id)])
        second = self._setup(account_id=account.id, name='Counter 2')
        self.assertEqual(second.provider, 'payos')
        action = second.action_setup()
        config = self.env['pos.config'].search([('name', '=', 'Counter 2')])
        self.assertEqual(self.env['vn.payment.account'].search_count([('name', 'in', ('Store A', 'Counter 2'))]), 1)
        self.assertEqual(self.env['pos.payment.method'].search_count([('vn_payment_account_id', '=', account.id)]), 1)
        self.assertIn(method, config.payment_method_ids)
        self.assertEqual(action['params']['next']['res_model'], 'pos.config')

    def test_existing_pos_gets_the_method(self):
        config = self.env['pos.config'].create({'name': 'Old POS'})
        self._setup(config_id=config.id).action_setup()
        self.assertEqual(self.env['pos.config'].search_count([('name', '=', 'Old POS')]), 1)
        self.assertTrue(config.payment_method_ids.filtered(lambda m: m.use_payment_terminal == 'vn_qr'))

    def test_open_session_blocks_and_rolls_back(self):
        config = self.env['pos.config'].create({'name': 'Busy POS'})
        self.env['pos.session'].create({'config_id': config.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            self._setup(config_id=config.id).action_setup()
        self.assertFalse(self.env['vn.payment.account'].search([('name', '=', 'Store A')]))

    def test_needs_the_rights_to_create_accounts(self):
        manager = new_test_user(self.env, 'vn_setup_manager', groups='point_of_sale.group_pos_manager')
        with self.assertRaises(AccessError):
            self.env['vn.payment.setup'].with_user(manager).create(
                {'provider': 'payos', 'name': 'Store B'}).action_setup()

    def test_form_fills_the_defaults(self):
        form = Form(self.env['vn.payment.setup'])
        form.provider = 'payos'
        self.assertEqual(form.method_name, 'PayOS QR')
        self.assertEqual(form.journal_id, self.journal)
        account = self.env['vn.payment.account'].create({'name': 'Store C', 'provider': 'payos'})
        form.account_id = account
        self.assertEqual(form.name, 'Store C')
        self.assertEqual(form.provider, 'payos')

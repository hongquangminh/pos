import base64
import io

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tests.common import new_test_user
from PIL import Image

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

    def _png(self):
        buffer = io.BytesIO()
        Image.new('RGB', (2, 2)).save(buffer, 'PNG')
        return base64.b64encode(buffer.getvalue()).decode()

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
        self.assertEqual((method.payment_provider, method.payment_method_type), ('vn_qr', 'external_qr'))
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
        qr_methods = config.payment_method_ids.filtered(lambda m: m.payment_provider == 'vn_qr')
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
        self.assertTrue(config.payment_method_ids.filtered(lambda m: m.payment_provider == 'vn_qr'))

    def test_open_session_still_gets_the_method(self):
        # Odoo 20 lets a POS with an open session gain a payment method (only removing one is blocked).
        config = self.env['pos.config'].create({'name': 'Busy POS'})
        self.env['pos.session'].create({'config_id': config.id})
        self._setup(config_id=config.id).action_setup()
        self.assertTrue(config.payment_method_ids.filtered(lambda m: m.payment_provider == 'vn_qr'))

    def test_needs_the_rights_to_create_accounts(self):
        manager = new_test_user(self.env, 'vn_setup_manager', groups='point_of_sale.group_pos_manager')
        with self.assertRaises(AccessError):
            self.env['vn.payment.setup'].with_user(manager).create(
                {'provider': 'payos', 'name': 'Store B'}).action_setup()

    # --- who can use the wizard and what it can reach ------------------------------
    # It works with the caller's own rights (no sudo()): only Administrators open it, and what an Administrator
    # cannot see (another company) it cannot touch either.

    def test_only_administrators_get_the_menu_and_the_wizard(self):
        menu = self.env.ref('pos_payment_vn_base.menu_vn_payment_setup')
        admin = new_test_user(self.env, 'vn_setup_admin', groups='base.group_system,point_of_sale.group_pos_manager')
        users = {
            name: new_test_user(self.env, f'vn_setup_{name}', groups=f'base.group_user,{group}')
            for name, group in (
                ('manager', 'point_of_sale.group_pos_manager'), ('cashier', 'point_of_sale.group_pos_user'))}
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(admin)._visible_menu_ids())
        wizard = self.env['vn.payment.setup'].with_user(admin).create({'provider': 'payos', 'name': 'Store B'})
        for name, user in users.items():
            with self.subTest(user=name):
                self.assertNotIn(menu.id, self.env['ir.ui.menu'].with_user(user)._visible_menu_ids())
                with self.assertRaises(AccessError):
                    self.env['vn.payment.setup'].with_user(user).create({'provider': 'payos', 'name': 'Store B'})
                with self.assertRaises(AccessError):  # a wizard record of the Administrator is not theirs to run
                    wizard.with_user(user).action_setup()
        self.assertFalse(self.env['vn.payment.account'].search([('name', '=', 'Store B')]))

    def test_an_administrator_cannot_set_up_a_company_they_are_not_in(self):
        other = self.env['res.company'].create({'name': 'Other Co'})
        admin = new_test_user(
            self.env, 'vn_setup_admin_a', groups='base.group_system', company_id=self.env.company.id,
            company_ids=[(6, 0, [self.env.company.id])])
        Setup = self.env['vn.payment.setup'].with_user(admin)
        vals = {'provider': 'payos', 'name': 'Store B', 'company_id': other.id, 'journal_id': self.journal.id}
        with self.assertRaises(UserError), self.cr.savepoint():  # refused at create or at set up
            Setup.create(vals).action_setup()
        self.assertFalse(self.env['vn.payment.account'].search([('name', '=', 'Store B')]))

    def test_the_account_and_the_pos_must_belong_to_the_company_of_the_wizard(self):
        other = self.env['res.company'].create({'name': 'Other Co'})
        account = self.env['vn.payment.account'].create({'name': 'Theirs', 'provider': 'payos', 'company_id': other.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            self._setup(account_id=account.id).action_setup()
        config = self.env['pos.config'].create({'name': 'Their POS'})
        self.env.cr.execute("UPDATE pos_config SET company_id = %s WHERE id = %s", (other.id, config.id))
        config.invalidate_recordset()
        with self.assertRaises(UserError), self.cr.savepoint():
            self._setup(config_id=config.id).action_setup()
        self.assertFalse(config.payment_method_ids.filtered('vn_payment_account_id'))

    def test_a_payment_method_cannot_use_an_account_of_another_company(self):
        other = self.env['res.company'].create({'name': 'Other Co'})
        account = self.env['vn.payment.account'].create({'name': 'Theirs', 'provider': 'payos', 'company_id': other.id})
        self._setup().action_setup()
        method = self.env['pos.payment.method'].search(
            [('vn_payment_account_id.name', '=', 'Store A'), ('payment_provider', '=', 'vn_qr')])
        with self.assertRaises(ValidationError), self.cr.savepoint():
            method.vn_payment_account_id = account
        with self.assertRaises(ValidationError), self.cr.savepoint():
            method.company_id = other

    def test_a_restricted_account_can_be_put_on_a_method_only_by_its_users(self):
        Account = self.env['vn.payment.account']
        Method = self.env['pos.payment.method']
        manager_a = new_test_user(self.env, 'vn_setup_mgr_a', groups='base.group_user,point_of_sale.group_pos_manager')
        manager_b = new_test_user(self.env, 'vn_setup_mgr_b', groups='base.group_user,point_of_sale.group_pos_manager')
        store_a = Account.create({'name': 'Store A', 'provider': 'payos', 'user_ids': manager_a})
        store_b = Account.create({'name': 'Store B', 'provider': 'payos', 'user_ids': manager_b})
        shared = Account.create({'name': 'Shared', 'provider': 'payos'})
        vals = {
            'name': 'QR', 'payment_provider': 'vn_qr', 'payment_method_type': 'external_qr', 'type': 'bank',
            'custom_image': self._png()}
        method_b = Method.create({**vals, 'vn_payment_account_id': store_b.id})
        # Not on the list: neither put the account on a method nor take a method off it.
        with self.assertRaises(AccessError), self.cr.savepoint():
            Method.with_user(manager_a).create({**vals, 'vn_payment_account_id': store_b.id})
        method_a = Method.with_user(manager_a).create({**vals, 'vn_payment_account_id': store_a.id})
        with self.assertRaises(AccessError), self.cr.savepoint():
            method_a.with_user(manager_a).vn_payment_account_id = store_b
        with self.assertRaises(AccessError), self.cr.savepoint():
            method_b.with_user(manager_a).vn_payment_account_id = store_a
        with self.assertRaises(AccessError), self.cr.savepoint():
            method_b.with_user(manager_a).vn_payment_account_id = shared
        self.assertEqual(method_b.vn_payment_account_id, store_b)
        # On the list, or an account without a list, or an Administrator: allowed.
        method_a.with_user(manager_a).vn_payment_account_id = shared
        method_a.with_user(manager_a).vn_payment_account_id = store_a
        method_b.with_user(manager_b).vn_payment_account_id = shared
        method_b.vn_payment_account_id = store_b  # Administrator (the test runs as superuser)
        method_b.with_user(manager_b).vn_payment_account_id = store_b

    def test_a_method_of_a_restricted_account_is_archived_or_deleted_only_by_its_users(self):
        Account = self.env['vn.payment.account']
        Method = self.env['pos.payment.method']
        manager_a = new_test_user(self.env, 'vn_setup_mgr_a2', groups='base.group_user,point_of_sale.group_pos_manager')
        manager_b = new_test_user(self.env, 'vn_setup_mgr_b2', groups='base.group_user,point_of_sale.group_pos_manager')
        store_b = Account.create({'name': 'Store B', 'provider': 'payos', 'user_ids': manager_b})
        shared = Account.create({'name': 'Shared', 'provider': 'payos'})
        vals = {
            'name': 'QR', 'payment_provider': 'vn_qr', 'payment_method_type': 'external_qr', 'type': 'bank',
            'custom_image': self._png()}
        method_b = Method.create({**vals, 'vn_payment_account_id': store_b.id})
        method_shared = Method.create({**vals, 'vn_payment_account_id': shared.id})
        # Another store's manager: neither archive, nor unarchive, nor delete.
        with self.assertRaises(AccessError), self.cr.savepoint():
            method_b.with_user(manager_a).active = False
        with self.assertRaises(AccessError), self.cr.savepoint():
            method_b.with_user(manager_a).unlink()
        self.assertTrue(method_b.exists().active)
        # Own store's manager, an Administrator, and a method of an account without a list: allowed.
        method_b.with_user(manager_b).active = False
        with self.assertRaises(AccessError), self.cr.savepoint():
            method_b.with_user(manager_a).active = True
        method_b.active = True  # Administrator (the test runs as superuser)
        method_shared.with_user(manager_a).active = False
        method_shared.with_user(manager_a).unlink()
        method_b.with_user(manager_b).unlink()
        self.assertFalse(method_b.exists())

    def test_a_restricted_account_stays_restricted_on_the_pos_it_is_added_to(self):
        vnd = self.env.ref('base.VND')
        cashier_a = new_test_user(self.env, 'vn_setup_cashier_a', groups='point_of_sale.group_pos_user')
        cashier_b = new_test_user(self.env, 'vn_setup_cashier_b', groups='point_of_sale.group_pos_user')
        self._setup().action_setup()
        account = self.env['vn.payment.account'].search([('name', '=', 'Store A')])
        account.user_ids = cashier_a
        self._setup(account_id=account.id, name='Counter 2').action_setup()
        self.assertEqual(account.user_ids, cashier_a)  # the wizard does not widen the list
        config = self.env['pos.config'].search([('name', '=', 'Counter 2')])
        config.currency_id = vnd
        method = config.payment_method_ids.filtered('vn_payment_account_id')
        self.patch(self.env.registry['vn.payment.account'], '_create_payment',
                   lambda acc, intent: intent.write({'provider_ref': f'ref{intent.id}', 'qr_code': 'qr'}))
        args = (method.id, config.id, 'line-1', 'order-1', 'Order 1', 2000)
        with self.assertRaises(AccessError):
            self.env['vn.payment.intent'].with_user(cashier_b).pos_create(*args)
        self.assertFalse(self.env['vn.payment.intent'].search([('pos_line_uuid', '=', 'line-1')]))
        self.assertEqual(self.env['vn.payment.intent'].with_user(cashier_a).pos_create(*args)['state'], 'pending')

    def test_form_fills_the_defaults(self):
        form = Form(self.env['vn.payment.setup'])
        form.provider = 'payos'
        self.assertEqual(form.method_name, 'PayOS QR')
        self.assertEqual(form.journal_id, self.journal)
        account = self.env['vn.payment.account'].create({'name': 'Store C', 'provider': 'payos'})
        form.account_id = account
        self.assertEqual(form.name, 'Store C')
        self.assertEqual(form.provider, 'payos')

from odoo.tests import TransactionCase, tagged
from odoo.tools import convert_file

DEMO = ('pos_payment_vn_zalopay', 'demo/vn_payment_demo.xml')


@tagged('post_install', '-at_install')
class TestDemoData(TransactionCase):

    def _load(self):
        # What `-u` does on a database with demo data; also creates the records when this database has none.
        convert_file(self.env, *DEMO, None, mode='update')

    def test_demo_data_loads_and_a_reload_keeps_the_users_changes(self):
        self._load()
        account = self.env.ref('pos_payment_vn_zalopay.demo_account')
        method = self.env.ref('pos_payment_vn_zalopay.demo_payment_method')
        config = self.env.ref('pos_payment_vn_zalopay.demo_pos_config')
        self.assertEqual(account.provider, 'zalopay')
        self.assertEqual((method.use_payment_terminal, method.vn_payment_account_id), ('vn_qr', account))
        self.assertEqual(config.payment_method_ids, method)
        account.name = 'My store'
        self._load()
        self.assertEqual(account.name, 'My store')
        self.assertEqual(self.env['vn.payment.account'].search_count([('provider', '=', 'zalopay')]), 1)

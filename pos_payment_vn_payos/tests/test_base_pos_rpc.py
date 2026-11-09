from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

# Tests of pos_payment_vn_base. They live here because the base module ships no provider:
# an account needs an adapter, and PayOS is the one every install has.


@tagged('post_install', '-at_install')
class TestBasePosRpc(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        vnd = cls.env.ref('base.VND')
        vnd.active = True
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'payos',
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'key',
        })
        cls.method = cls.env['pos.payment.method'].create({
            'name': 'QR', 'use_payment_terminal': 'vn_qr', 'vn_payment_account_id': cls.account.id,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS', 'payment_method_ids': [(4, cls.method.id)]})
        cls.config.currency_id = vnd
        cls.session = cls.env['pos.session'].create({'config_id': cls.config.id})
        cls.other_company = cls.env['res.company'].create({'name': 'Other Co'})
        # A company without a chart of accounts cannot get a POS config, so move one over in SQL.
        cls.other_config = cls.env['pos.config'].create({'name': 'Other POS'})
        cls.env.cr.execute(
            "UPDATE pos_config SET company_id = %s WHERE id = %s", (cls.other_company.id, cls.other_config.id))
        cls.other_config.invalidate_recordset()
        cls.cashier = new_test_user(cls.env, 'vn_cashier', groups='point_of_sale.group_pos_user')

    def setUp(self):
        super().setUp()

        def fake_create(account, intent):
            intent.write({'provider_ref': f'ref{intent.id}', 'qr_code': 'qr'})

        self.patch(self.env.registry['vn.payment.account'], '_create_payment', fake_create)
        self.patch(self.env.registry['vn.payment.account'], '_cancel_payment', lambda account, intent: None)

    def _intent(self, state='paid', uuid='line-1', amount=2000, config=None):
        return self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': (config or self.config).id,
            'pos_line_uuid': uuid, 'amount': amount, 'state': state,
            'provider_ref': f'ref-{uuid}-{state}',
        })

    def _order(self, uuid, amount=2000):
        order = self.env['pos.order'].create({
            'session_id': self.session.id, 'company_id': self.env.company.id,
            'amount_tax': 0, 'amount_total': 0, 'amount_paid': 0, 'amount_return': 0, 'lines': [],
        })
        self.env['pos.payment'].create({
            'pos_order_id': order.id, 'payment_method_id': self.method.id, 'amount': amount, 'uuid': uuid,
        })
        return order

    # --- pos_create -------------------------------------------------------------

    def test_pos_create_is_idempotent_for_the_same_line(self):
        Intent = self.env['vn.payment.intent'].with_user(self.cashier)
        first = Intent.pos_create(self.method.id, self.config.id, 'line-1', 'order-1', 'Order 1', 2000)
        again = Intent.pos_create(self.method.id, self.config.id, 'line-1', 'order-1', 'Order 1', 2000)
        self.assertEqual(first['id'], again['id'])

    def test_pos_create_checks_access_before_sudo(self):
        Intent = self.env['vn.payment.intent'].with_user(self.cashier)
        with self.assertRaises(AccessError):
            Intent.pos_create(self.method.id, self.other_config.id, 'line-1', 'order-1', 'Order 1', 2000)
        self.assertFalse(self.env['vn.payment.intent'].search([('config_id', '=', self.other_config.id)]))

    def test_bus_message_names_the_payment_method(self):
        sent = []
        self.patch(self.env.registry['pos.config'], '_notify', lambda config, *args, **kw: sent.append(args))
        intent = self._intent('pending')
        intent.payment_method_id = self.method
        intent._notify_pos()
        self.assertEqual(sent, [('VN_PAYMENT_UPDATE', {'id': intent.id, 'pm_id': self.method.id})])

    # --- pos_cancel_line --------------------------------------------------------

    def test_cancel_line_keeps_a_paid_line(self):
        intent = self._intent('paid')
        self.assertFalse(self.env['vn.payment.intent'].pos_cancel_line(self.config.id, 'line-1'))
        self.assertEqual(intent.state, 'paid')

    def test_cancel_line_cancels_a_pending_line(self):
        intent = self._intent('pending')
        self.assertTrue(self.env['vn.payment.intent'].pos_cancel_line(self.config.id, 'line-1'))
        self.assertEqual(intent.state, 'cancelled')

    # --- order validation -------------------------------------------------------

    def test_order_with_a_paid_intent_passes_and_links_it(self):
        intent = self._intent('paid')
        order = self._order('line-1')
        order._check_vn_qr_payments()
        self.assertEqual((intent.pos_payment_id, intent.pos_order_id), (order.payment_ids, order))

    def test_order_without_a_paid_intent_is_refused(self):
        self._intent('pending')
        with self.assertRaises(UserError):
            self._order('line-1')._check_vn_qr_payments()

    def test_intent_already_used_by_another_payment_does_not_count(self):
        # pos.payment.uuid is unique, so a replay can only come from an intent linked elsewhere.
        used = self._order('line-1').payment_ids
        self._intent('paid', uuid='line-2').pos_payment_id = used
        with self.assertRaises(UserError):
            self._order('line-2')._check_vn_qr_payments()

    def test_intent_of_another_config_does_not_count(self):
        self._intent('paid', config=self.other_config)
        with self.assertRaises(UserError):
            self._order('line-1')._check_vn_qr_payments()

    def test_missing_line_uuid_does_not_match_an_unlinked_intent(self):
        self._intent('paid', uuid=False)
        with self.assertRaises(UserError):
            self._order(False)._check_vn_qr_payments()

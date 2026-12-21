from datetime import timedelta

from odoo import fields
from odoo.addons.pos_payment_vn_base.models.vn_payment_account import VnProviderDown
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

    def _intent(self, state='paid', uuid='line-1', amount=2000, config=None, method=None):
        return self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': (config or self.config).id,
            'payment_method_id': (method or self.method).id, 'pos_line_uuid': uuid, 'amount': amount, 'state': state,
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

    def test_manager_does_not_see_accounts_and_payments_of_another_company(self):
        manager = new_test_user(self.env, 'vn_manager', groups='point_of_sale.group_pos_manager')
        other_account = self.env['vn.payment.account'].create({
            'name': 'Other', 'provider': 'payos', 'company_id': self.other_company.id,
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'key',
        })
        mine = self._intent()
        theirs = self.env['vn.payment.intent'].create({
            'account_id': other_account.id, 'config_id': self.other_config.id, 'amount': 2000, 'provider_ref': 'x',
        })
        accounts = self.env['vn.payment.account'].with_user(manager).search([])
        self.assertIn(self.account, accounts)
        self.assertNotIn(other_account, accounts)
        intents = self.env['vn.payment.intent'].with_user(manager).search([])
        self.assertIn(mine, intents)
        self.assertNotIn(theirs, intents)
        with self.assertRaises(AccessError):
            theirs.with_user(manager).read(['amount'])
        Refund = self.env['vn.payment.refund']
        refunds = Refund.create([
            {'intent_id': intent.id, 'config_id': intent.config_id.id, 'amount': 2000, 'provider_ref': f'r{intent.id}'}
            for intent in (mine, theirs)])
        self.assertEqual(Refund.with_user(manager).search([]), refunds[0])

    # --- pos_create -------------------------------------------------------------

    def test_pos_create_is_idempotent_for_the_same_line(self):
        Intent = self.env['vn.payment.intent'].with_user(self.cashier)
        first = Intent.pos_create(self.method.id, self.config.id, 'line-1', 'order-1', 'Order 1', 2000)
        again = Intent.pos_create(self.method.id, self.config.id, 'line-1', 'order-1', 'Order 1', 2000)
        self.assertEqual(first['id'], again['id'])

    def test_pos_create_with_a_new_amount_refuses_when_the_cancel_finds_the_first_qr_paid(self):
        Intent = self.env['vn.payment.intent'].with_user(self.cashier)
        Intent.pos_create(self.method.id, self.config.id, 'line-1', 'order-1', 'Order 1', 2000)
        self.patch(self.env.registry['vn.payment.account'], '_cancel_payment',
                   lambda account, intent: intent._mark_paid('T1', 2000))
        with self.assertRaises(UserError):
            Intent.pos_create(self.method.id, self.config.id, 'line-1', 'order-1', 'Order 1', 3000)
        # No second QR. (The error rolls the `paid` back; the webhook or the cron writes it again.)
        self.assertEqual(self.env['vn.payment.intent'].search_count([('pos_line_uuid', '=', 'line-1')]), 1)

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

    # --- another store -----------------------------------------------------------
    # A store is a company here: the stock record rule on pos.config is what keeps a cashier of one store out of the
    # configs of another, and every RPC must check it as the caller before it switches to sudo().

    def _other_store_intent(self, state='pending'):
        account = self.env['vn.payment.account'].create({
            'name': 'Store B', 'provider': 'payos', 'company_id': self.other_company.id,
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'key',
        })
        return self.env['vn.payment.intent'].create({
            'account_id': account.id, 'config_id': self.other_config.id, 'pos_line_uuid': 'line-b',
            'amount': 2000, 'state': state, 'provider_ref': 'ref-b',
        })

    def test_a_cashier_cancels_a_payment_of_their_own_store(self):
        # The control of the tests below: the same calls work on a store the cashier can access.
        intent = self._intent('pending')
        result = self.env['vn.payment.intent'].with_user(self.cashier).pos_cancel(intent.id)
        self.assertEqual((result['state'], intent.state), ('cancelled', 'cancelled'))

    def test_a_cashier_cannot_read_cancel_or_check_a_payment_of_another_store(self):
        intent = self._other_store_intent()
        queried = []
        self.patch(self.env.registry['vn.payment.account'], '_query_payment', lambda account, i: queried.append(i.id))
        Intent = self.env['vn.payment.intent'].with_user(self.cashier)
        for rpc in (Intent.pos_get_state, Intent.pos_cancel, Intent.pos_check):
            with self.subTest(rpc=rpc.__name__), self.assertRaises(AccessError):
                rpc(intent.id)
        self.assertEqual(intent.state, 'pending')
        self.assertFalse(queried)  # the provider of the other store was not even asked

    def test_a_cashier_cannot_cancel_a_line_of_another_store(self):
        intent = self._other_store_intent()
        with self.assertRaises(AccessError):
            self.env['vn.payment.intent'].with_user(self.cashier).pos_cancel_line(self.other_config.id, 'line-b')
        self.assertEqual(intent.state, 'pending')

    # --- another store of the same company ---------------------------------------
    # Odoo's rules only separate companies; the user list of an account is what separates two stores of one company.

    def _restrict_to(self, *users):
        self.account.user_ids = [(6, 0, [u.id for u in users])]

    def test_a_cashier_off_the_user_list_cannot_use_the_account(self):
        intent = self._intent('pending')
        self._restrict_to(new_test_user(self.env, 'vn_cashier_b', groups='point_of_sale.group_pos_user'))
        Intent = self.env['vn.payment.intent'].with_user(self.cashier)
        for rpc, args in ((Intent.pos_get_state, (intent.id,)), (Intent.pos_cancel, (intent.id,)),
                          (Intent.pos_check, (intent.id,)), (Intent.pos_cancel_line, (self.config.id, 'line-1')),
                          (Intent.pos_create, (self.method.id, self.config.id, 'line-2', 'order-2', 'Order 2', 2000))):
            with self.subTest(rpc=rpc.__name__), self.assertRaises(AccessError):
                rpc(*args)
        self.assertEqual(intent.state, 'pending')
        self.assertEqual(self.env['vn.payment.intent'].search_count([('pos_line_uuid', '=', 'line-2')]), 0)

    def test_a_cashier_on_the_user_list_and_an_administrator_can_use_the_account(self):
        intent = self._intent('pending', uuid='line-1')
        admin = new_test_user(self.env, 'vn_admin', groups='base.group_system,point_of_sale.group_pos_user')
        self._restrict_to(self.cashier)
        for user in (self.cashier, admin):
            self.assertEqual(self.env['vn.payment.intent'].with_user(user).pos_get_state(intent.id)['id'], intent.id)

    def test_the_user_list_limits_what_a_pos_manager_sees_but_not_an_administrator(self):
        manager = new_test_user(self.env, 'vn_manager_b', groups='point_of_sale.group_pos_manager')
        admin = new_test_user(self.env, 'vn_admin_b', groups='base.group_system,point_of_sale.group_pos_manager')
        intent = self._intent()
        for user in (manager, admin):  # no list: every POS user of the company
            self.assertTrue(self.env['vn.payment.intent'].with_user(user).search([('id', '=', intent.id)]))
        self._restrict_to(self.cashier)
        for model, record in (('vn.payment.account', self.account), ('vn.payment.intent', intent)):
            with self.subTest(model=model):
                self.assertFalse(self.env[model].with_user(manager).search([('id', '=', record.id)]))
                self.assertTrue(self.env[model].with_user(admin).search([('id', '=', record.id)]))
        self._restrict_to(manager)
        self.assertTrue(self.env['vn.payment.account'].with_user(manager).search([('id', '=', self.account.id)]))

    def test_a_non_pos_user_cannot_use_any_rpc(self):
        intent = self._intent('pending')
        portal = new_test_user(self.env, 'vn_not_pos', groups='base.group_user')
        Intent = self.env['vn.payment.intent'].with_user(portal)
        for rpc, args in ((Intent.pos_get_state, (intent.id,)), (Intent.pos_cancel, (intent.id,)),
                          (Intent.pos_check, (intent.id,)), (Intent.pos_cancel_line, (self.config.id, 'line-1'))):
            with self.subTest(rpc=rpc.__name__), self.assertRaises(AccessError):
                rpc(*args)
        self.assertEqual(intent.state, 'pending')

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

    def test_intent_of_another_qr_method_does_not_count(self):
        # Paid into the bank account of another QR method of the same POS: the line cannot claim that money.
        account_b = self.env['vn.payment.account'].create({'name': 'Store A, account B', 'provider': 'payos'})
        method_b = self.env['pos.payment.method'].create({
            'name': 'QR B', 'use_payment_terminal': 'vn_qr', 'vn_payment_account_id': account_b.id,
        })
        self._intent('paid', method=method_b)
        with self.assertRaises(UserError):
            self._order('line-1')._check_vn_qr_payments()

    def test_missing_line_uuid_does_not_match_an_unlinked_intent(self):
        self._intent('paid', uuid=False)
        with self.assertRaises(UserError):
            self._order(False)._check_vn_qr_payments()

    # --- cron -------------------------------------------------------------------

    def _age(self, intent, minutes):
        self.env.cr.execute(
            "UPDATE vn_payment_intent SET create_date = create_date - %s * interval '1 minute' WHERE id = %s",
            (minutes, intent.id))
        intent.invalidate_recordset()

    def _provider_answers(self, answer):
        """Patch the provider query; `answer` is a result dict, or an exception to raise. Returns the call list."""
        calls = []

        def fake(account, intent):
            calls.append(intent.id)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.patch(self.env.registry['vn.payment.account'], '_query_payment', fake)
        return calls

    def test_cron_expires_a_pending_intent_even_when_the_provider_fails(self):
        intent = self._intent('pending')
        self._age(intent, 40)
        self._provider_answers(UserError('provider down'))
        with self.assertNoLogs('odoo.addons.pos_payment_vn_base.models.vn_payment_intent', 'ERROR'):
            self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(intent.state, 'expired')

    def test_cron_commits_after_each_intent_so_row_locks_do_not_pile_up(self):
        self._intent('pending', uuid='line-1')
        self._intent('pending', uuid='line-2')
        self._provider_answers({'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False})
        commits = []
        self.patch(self.env.registry['vn.payment.intent'], '_commit_poll', lambda intents: commits.append(1))
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(len(commits), 2)

    def test_cron_keeps_a_young_pending_intent_and_does_not_hammer_the_provider(self):
        intent = self._intent('pending')
        self._provider_answers(UserError('provider down'))
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(intent.state, 'pending')
        self.assertTrue(intent.last_checked)  # kept even though the query failed

    def test_cron_asks_a_provider_that_is_down_once_per_run_and_still_expires(self):
        young, old = self._intent('pending', uuid='line-1'), self._intent('pending', uuid='line-2')
        self._age(old, 40)
        calls = self._provider_answers(VnProviderDown('down'))
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(len(calls), 1)  # a timeout per intent would keep the cron worker busy until it is killed
        self.assertEqual((old.state, young.state), ('expired', 'pending'))

    def test_cron_asks_again_after_a_refusal_that_is_not_an_outage(self):
        self._intent('pending', uuid='line-1')
        self._intent('pending', uuid='line-2')
        calls = self._provider_answers(UserError('this link is unknown'))  # one intent's own problem
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(len(calls), 2)

    def test_cron_marks_a_transfer_found_by_the_query_as_paid(self):
        intent = self._intent('pending')
        self._provider_answers({'paid': True, 'amount': 2000, 'txn_id': None, 'cancelled': False})
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(intent.state, 'paid')

    def test_cron_waits_before_rechecking_a_cancelled_intent(self):
        intent = self._intent('pending')
        intent._close('cancelled')
        calls = self._provider_answers({'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False})
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(calls, [])  # just closed: the next look is 6 hours away
        intent.last_checked = fields.Datetime.now() - timedelta(hours=7)
        self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(calls, [intent.id])

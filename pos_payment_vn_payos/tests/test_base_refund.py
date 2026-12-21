from datetime import timedelta

from odoo import fields
from odoo.addons.pos_payment_vn_base.models.vn_payment_account import VnProviderDown
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user
from odoo.tools import mute_logger

# Tests of the refund flow of pos_payment_vn_base. They live here for the same reason as test_base_pos_rpc.py:
# the base module ships no provider. PayOS has no refund API, so the adapter hooks are patched.

BASE_LOGGER = 'odoo.addons.pos_payment_vn_base.models.vn_payment_refund'


@tagged('post_install', '-at_install')
class TestBaseRefund(TransactionCase):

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
        cls.other_config = cls.env['pos.config'].create({'name': 'Other POS'})
        cls.env.cr.execute(
            "UPDATE pos_config SET company_id = %s WHERE id = %s", (cls.other_company.id, cls.other_config.id))
        cls.other_config.invalidate_recordset()
        cls.cashier = new_test_user(cls.env, 'vn_refund_cashier', groups='point_of_sale.group_pos_user')

    def setUp(self):
        super().setUp()
        Account = self.env.registry['vn.payment.account']
        self.calls = []
        self.answers = [{'state': 'done', 'txn_id': 'T1'}]

        def fake_refund(account, refund):
            self.calls.append(refund.id)
            answer = self.answers[min(len(self.calls), len(self.answers)) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.patch(Account, '_refund_supported', lambda account: True)
        self.patch(Account, '_refund_payment', fake_refund)

    def _paid_order(self, uuid='pay-1', amount=2000):
        """A paid QR payment synced as the payment of an order."""
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'pos_line_uuid': uuid, 'amount': amount,
            'state': 'paid', 'paid_amount': amount, 'provider_ref': f'ref-{uuid}', 'provider_txn_id': f'txn-{uuid}',
        })
        order = self.env['pos.order'].create({
            'session_id': self.session.id, 'company_id': self.env.company.id,
            'amount_tax': 0, 'amount_total': 0, 'amount_paid': 0, 'amount_return': 0, 'lines': [],
        })
        self.env['pos.payment'].create({
            'pos_order_id': order.id, 'payment_method_id': self.method.id, 'amount': amount, 'uuid': uuid,
        })
        self.assertEqual(intent.pos_order_id, order)
        return order, intent

    def _refund(self, order, amount=2000, uuid='ref-line-1', config=None):
        return self.env['vn.payment.refund'].with_user(self.cashier).pos_refund(
            self.method.id, (config or self.config).id, uuid, 'order-uuid', 'Order R', amount, [order.id])

    def _other_store_refund(self, state='failed'):
        account = self.env['vn.payment.account'].create({
            'name': 'Store B', 'provider': 'payos', 'company_id': self.other_company.id,
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'key',
        })
        intent = self.env['vn.payment.intent'].create({
            'account_id': account.id, 'config_id': self.other_config.id, 'pos_line_uuid': 'pay-b', 'amount': 2000,
            'state': 'paid', 'paid_amount': 2000, 'provider_ref': 'ref-b', 'provider_txn_id': 'txn-b',
        })
        return self.env['vn.payment.refund'].create({
            'intent_id': intent.id, 'config_id': self.other_config.id, 'pos_line_uuid': 'ref-b',
            'amount': 2000, 'state': state, 'provider_ref': 'refund-b',
        })

    def test_a_cashier_cannot_refund_through_another_store(self):
        order, intent = self._paid_order()
        with self.assertRaises(AccessError):
            self._refund(order, config=self.other_config)
        self.assertFalse(self.env['vn.payment.refund'].search([]))
        self.assertFalse(self.calls)  # the provider was not called

    def test_a_cashier_cannot_mark_a_refund_of_another_store_done_by_hand(self):
        refund = self._other_store_refund('failed')
        with self.assertRaises(AccessError):
            self.env['vn.payment.refund'].with_user(self.cashier).pos_refund_manual(refund.id)
        self.assertEqual(refund.state, 'failed')  # `manual` would count as money sent and block a real refund

    def test_a_cashier_off_the_user_list_cannot_refund_or_mark_a_refund_by_hand(self):
        order, intent = self._paid_order()
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        refund.state = 'failed'
        cashier_b = new_test_user(self.env, 'vn_refund_cashier_b', groups='point_of_sale.group_pos_user')
        self.account.user_ids = cashier_b
        self.calls.clear()
        with self.assertRaises(AccessError):
            self._refund(order, uuid='ref-line-2')
        with self.assertRaises(AccessError):
            self.env['vn.payment.refund'].with_user(self.cashier).pos_refund_manual(refund.id)
        self.assertEqual(refund.state, 'failed')
        self.assertFalse(self.calls)
        manager = new_test_user(self.env, 'vn_refund_manager_b', groups='point_of_sale.group_pos_manager')
        self.assertFalse(self.env['vn.payment.refund'].with_user(manager).search([('id', '=', refund.id)]))

    def test_a_non_pos_user_cannot_refund_or_mark_a_refund_by_hand(self):
        order, intent = self._paid_order()
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        refund.state = 'failed'
        user = new_test_user(self.env, 'vn_not_pos_refund', groups='base.group_user')
        Refund = self.env['vn.payment.refund'].with_user(user)
        with self.assertRaises(AccessError):
            Refund.pos_refund(self.method.id, self.config.id, 'x', 'order-uuid', 'Order R', 1, [order.id])
        with self.assertRaises(AccessError):
            Refund.pos_refund_manual(refund.id)
        self.assertEqual(refund.state, 'failed')

    def test_the_original_order_records_who_refunded_it(self):
        # `origin_order_ids` comes from the browser: the order it names must show who asked for the refund.
        order, intent = self._paid_order()
        self._refund(order, 1500)
        note = order.message_ids[:1]
        self.assertEqual(note.author_id, self.cashier.partner_id)
        self.assertIn(self.cashier.name, note.body)
        self.assertIn('1500', note.body)
        self.assertIn('Order R', note.body)

    def test_the_refund_goes_through_the_provider_and_is_recorded(self):
        order, intent = self._paid_order()
        result = self._refund(order, 1500)
        self.assertEqual(result['state'], 'done')
        refund = self.env['vn.payment.refund'].browse(result['refund_id'])
        self.assertEqual((refund.intent_id, refund.amount, refund.provider_txn_id), (intent, 1500, 'T1'))
        self.assertEqual(intent.refunded_amount, 1500)

    def test_the_same_line_is_never_refunded_twice(self):
        order, intent = self._paid_order()
        first = self._refund(order, 1500)
        again = self._refund(order, 1500)
        self.assertEqual(first['refund_id'], again['refund_id'])
        self.assertEqual(len(self.calls), 1)

    def test_a_double_click_that_used_up_the_payment_gets_the_refund_already_made(self):
        order, intent = self._paid_order()
        Refund = self.env['vn.payment.refund']
        first = self._refund(order)
        # The second request waited for the lock: its first look finds nothing, by the second the first one is done.
        lookups = []

        def find_done(model, config, uuid):
            lookups.append(uuid)
            return Refund.browse(first['refund_id']) if len(lookups) > 1 else Refund

        self.patch(type(Refund), '_find_done', find_done)
        again = self._refund(order)
        self.assertEqual((again['state'], again['refund_id']), ('done', first['refund_id']))
        self.assertEqual(len(self.calls), 1)

    def test_a_refund_cannot_exceed_what_is_left_of_the_payment(self):
        order, intent = self._paid_order()
        self.assertEqual(self._refund(order, 1500, uuid='a')['state'], 'done')
        over = self._refund(order, 1000, uuid='b')
        self.assertEqual((over['state'], over['refund_id']), ('failed', False))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self._refund(order, 500, uuid='c')['state'], 'done')

    def test_a_payment_of_another_order_is_not_refunded(self):
        order, intent = self._paid_order()
        other_order, other_intent = self._paid_order('pay-2')
        self.assertEqual(self._refund(order, 2000)['state'], 'done')
        self.assertEqual(other_intent.refunded_amount, 0)

    def test_without_a_refund_api_the_cashier_transfers_by_hand(self):
        order, intent = self._paid_order()
        self.patch(self.env.registry['vn.payment.account'], '_refund_supported', lambda account: False)
        self.assertEqual(self._refund(order), {'state': 'manual'})
        self.assertFalse(self.env['vn.payment.refund'].search([]))

    def test_a_refusal_is_recorded_can_be_retried_and_can_be_done_by_hand(self):
        order, intent = self._paid_order()
        self.answers = [{'state': 'failed', 'message': 'Refund not allowed'}, {'state': 'done'}]
        refused = self._refund(order, uuid='a')
        self.assertEqual((refused['state'], refused['message']), ('failed', 'Refund not allowed'))
        self.assertEqual(intent.refunded_amount, 0)  # nothing was refunded: the money can be asked again
        self.env['vn.payment.refund'].with_user(self.cashier).pos_refund_manual(refused['refund_id'])
        self.assertEqual(self.env['vn.payment.refund'].browse(refused['refund_id']).state, 'manual')
        self.assertEqual(intent.refunded_amount, 2000)  # done by hand: the money is gone
        self.assertEqual(self._refund(order, 2000, uuid='b')['state'], 'failed')

    @mute_logger(BASE_LOGGER)
    def test_a_lost_answer_is_pending_and_is_not_sent_again(self):
        order, intent = self._paid_order()
        self.answers = [UserError("timeout")]
        result = self._refund(order)
        self.assertEqual(result['state'], 'pending')
        self.assertIn('unknown', result['message'])
        self.assertEqual(self._refund(order)['state'], 'pending')
        self.assertEqual(len(self.calls), 1)

    def test_the_cron_closes_a_pending_refund_and_reports_a_late_failure(self):
        order, intent = self._paid_order()
        self.answers = [{'state': 'pending'}]
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        refund.pos_order_id = order
        Account = self.env.registry['vn.payment.account']
        self.patch(Account, '_query_refund', lambda account, refund: {'state': 'pending'})
        self.env['vn.payment.refund']._cron_poll_refunds()
        self.assertEqual(refund.state, 'pending')
        self.patch(Account, '_query_refund', lambda account, refund: {'state': 'failed', 'message': 'bank said no'})
        self.env['vn.payment.refund']._cron_poll_refunds()
        self.assertEqual(refund.state, 'failed')
        self.assertIn('bank said no', order.message_ids[0].body)

    def test_the_refund_is_linked_to_the_refund_payment_when_the_pos_syncs_it(self):
        order, intent = self._paid_order()
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        refund_order = self.env['pos.order'].create({
            'session_id': self.session.id, 'company_id': self.env.company.id,
            'amount_tax': 0, 'amount_total': 0, 'amount_paid': 0, 'amount_return': 0, 'lines': [],
        })
        payment = self.env['pos.payment'].create({
            'pos_order_id': refund_order.id, 'payment_method_id': self.method.id, 'amount': -2000,
            'uuid': 'ref-line-1',
        })
        self.assertEqual((refund.pos_payment_id, refund.pos_order_id), (payment, refund_order))

    def test_access_is_checked_before_sudo(self):
        order, intent = self._paid_order()
        with self.assertRaises(AccessError):
            self._refund(order, config=self.other_config)
        self.assertFalse(self.env['vn.payment.refund'].search([]))

    def test_the_refund_amount_must_be_positive(self):
        order, intent = self._paid_order()
        with self.assertRaises(UserError):
            self._refund(order, 0)

    def test_the_refund_list_is_for_pos_managers_only(self):
        Refund = self.env['vn.payment.refund']
        Refund.with_user(new_test_user(self.env, 'vn_refund_manager', groups='point_of_sale.group_pos_manager')
                         ).check_access('read')
        with self.assertRaises(AccessError):
            Refund.with_user(self.cashier).check_access('read')

    # ---- a provider without refund API (PayOS): the cashier transfers by hand ----------------------------------

    def _record_manual(self, order, amount=2000, uuid='ref-line-1', user=None):
        Refund = self.env['vn.payment.refund'].with_user(user or self.cashier)
        return Refund.pos_refund_record_manual(
            self.method.id, self.config.id, uuid, 'order-uuid', 'Order R', amount, [order.id])

    def test_a_transfer_by_hand_is_recorded_and_noted_on_the_order(self):
        self.patch(self.env.registry['vn.payment.account'], '_refund_supported', lambda account: False)
        order, intent = self._paid_order()
        Refund = self.env['vn.payment.refund']
        self.assertEqual(Refund.with_user(self.cashier).pos_refund(
            self.method.id, self.config.id, 'ref-line-1', 'order-uuid', 'Order R', 1500, [order.id]),
            {'state': 'manual'})  # the cashier is asked to transfer; nothing is written until they confirm
        self.assertFalse(Refund.search([]))
        refund = Refund.browse(self._record_manual(order, 1500))
        self.assertEqual((refund.state, refund.amount, refund.intent_id), ('manual', 1500, intent))
        self.assertIn(self.cashier.name, refund.message)
        self.assertEqual(intent.refunded_amount, 1500)
        note = order.message_ids[:1]
        self.assertEqual(note.author_id, self.cashier.partner_id)
        self.assertIn('1500', note.body)
        self.assertFalse(self.calls)  # no provider call
        self.assertEqual(self._record_manual(order, 1500), refund.id)  # a retry after F5 finds it
        self.assertEqual(Refund.search_count([]), 1)

    def test_a_transfer_by_hand_cannot_exceed_what_is_left_of_the_payment(self):
        self.patch(self.env.registry['vn.payment.account'], '_refund_supported', lambda account: False)
        order, intent = self._paid_order()
        self.assertTrue(self._record_manual(order, 1500, uuid='a'))
        self.assertFalse(self._record_manual(order, 1000, uuid='b'))
        self.assertEqual(self.env['vn.payment.refund'].search_count([]), 1)

    def test_a_transfer_by_hand_is_refused_when_the_provider_has_a_refund_api(self):
        order, intent = self._paid_order()  # setUp: refund API on
        with self.assertRaises(UserError):
            self._record_manual(order)
        self.assertFalse(self.env['vn.payment.refund'].search([]))

    def test_a_transfer_by_hand_checks_the_store(self):
        self.patch(self.env.registry['vn.payment.account'], '_refund_supported', lambda account: False)
        order, intent = self._paid_order()
        Refund = self.env['vn.payment.refund']
        with self.assertRaises(AccessError):
            Refund.with_user(self.cashier).pos_refund_record_manual(
                self.method.id, self.other_config.id, 'x', 'order-uuid', 'Order R', 2000, [order.id])
        outsider = new_test_user(self.env, 'vn_not_pos_manual', groups='base.group_user')
        with self.assertRaises(AccessError):
            self._record_manual(order, user=outsider)
        self.assertFalse(Refund.search([]))

    def test_confirming_by_hand_after_a_refusal_leaves_a_note(self):
        order, intent = self._paid_order()
        self.answers = [{'state': 'failed', 'message': 'refused'}]
        result = self._refund(order)
        notes = len(order.message_ids)
        self.env['vn.payment.refund'].with_user(self.cashier).pos_refund_manual(result['refund_id'])
        refund = self.env['vn.payment.refund'].browse(result['refund_id'])
        self.assertEqual((refund.state, refund.message), ('manual', 'refused'))
        self.assertEqual(len(order.message_ids), notes + 1)
        self.assertIn('by hand', order.message_ids[:1].body)

    def test_the_refund_cron_does_not_log_an_error_when_the_provider_is_down(self):
        order, intent = self._paid_order()
        self.answers = [{'state': 'pending'}]
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])

        def down(account, refund):
            raise VnProviderDown('down')

        self.patch(self.env.registry['vn.payment.account'], '_query_refund', down)
        with self.assertNoLogs(BASE_LOGGER, 'ERROR'):
            self.env['vn.payment.refund']._cron_poll_refunds()
        self.assertEqual(refund.state, 'pending')  # asked again at the next run

    # --- review against the refund order ---------------------------------------

    def _line(self, order, qty, refunded=None):
        product = self.env['product.product'].search([('name', '=', 'VN refund item')], limit=1) \
            or self.env['product.product'].create({'name': 'VN refund item', 'list_price': 2000})
        return self.env['pos.order.line'].create({
            'order_id': order.id, 'product_id': product.id, 'qty': qty, 'price_unit': 2000,
            'price_subtotal': 2000 * qty, 'price_subtotal_incl': 2000 * qty,
            'refunded_orderline_id': refunded.id if refunded else False,
        })

    def _sync_refund_order(self, refunded_order, amount=2000, uuid='ref-line-1'):
        """What the POS syncs: a refund order whose line refunds `refunded_order`, paid back by QR (negative)."""
        refund_order = self.env['pos.order'].create({
            'session_id': self.session.id, 'company_id': self.env.company.id,
            'amount_tax': 0, 'amount_total': 0, 'amount_paid': 0, 'amount_return': 0, 'lines': [],
        })
        origin_line = refunded_order.lines[:1] or self._line(refunded_order, 1)
        self._line(refund_order, -1, refunded=origin_line)
        self.env['pos.payment'].create({
            'pos_order_id': refund_order.id, 'payment_method_id': self.method.id, 'amount': -amount, 'uuid': uuid,
        })
        return refund_order

    def _age(self, refund, hours=7):
        self.env.cr.execute("UPDATE vn_payment_refund SET create_date = %s WHERE id = %s",
                            (fields.Datetime.now() - timedelta(hours=hours), refund.id))
        refund.invalidate_recordset()

    def _reviewed(self, refund):
        self._age(refund)
        self.env['vn.payment.refund']._cron_review_refunds()
        refund.invalidate_recordset()
        return refund.review_needed

    def test_a_refund_held_by_its_refund_order_passes_the_review(self):
        order, intent = self._paid_order()
        self._line(order, 1)
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        self._sync_refund_order(order)
        self.assertFalse(self._reviewed(refund))
        self.assertTrue(refund.review_checked)

    def test_a_refund_without_a_refund_order_is_flagged_for_the_managers(self):
        manager = new_test_user(self.env, 'vn_refund_manager', groups='point_of_sale.group_pos_manager')
        order, intent = self._paid_order()
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        self.assertEqual(refund.session_id, self.session)
        notes = len(order.message_ids)
        self.assertTrue(self._reviewed(refund))
        self.assertIn('No refund order', refund.review_note)
        self.assertEqual(len(order.message_ids), notes + 1)
        self.assertIn('needs a review', order.message_ids[:1].body)
        activities = self.session.activity_ids
        self.assertIn(manager, activities.user_id)
        self.assertTrue(all(a.summary == f"Review QR refund {refund.provider_ref}" for a in activities))
        # Reviewed once: the next run does not flag it again.
        self.env['vn.payment.refund']._cron_review_refunds()
        self.assertEqual(self.session.activity_ids, activities)

    def test_a_refund_order_with_another_amount_or_order_is_flagged(self):
        for case, (amount, refunds_the_paid_order) in {'amount': (1000, True), 'order': (2000, False)}.items():
            with self.subTest(case=case):
                order, intent = self._paid_order(uuid=f'pay-{case}')
                self._line(order, 1)
                refund = self.env['vn.payment.refund'].browse(
                    self._refund(order, uuid=f'ref-{case}')['refund_id'])
                other, _intent = self._paid_order(uuid=f'other-{case}')
                self._sync_refund_order(order if refunds_the_paid_order else other, amount=amount,
                                        uuid=f'ref-{case}')
                self.assertTrue(self._reviewed(refund))
                self.assertIn('shows 1000' if case == 'amount' else 'does not refund', refund.review_note)

    def test_a_refund_order_synced_late_clears_the_flag(self):
        order, intent = self._paid_order()
        self._line(order, 1)
        refund = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        self.assertTrue(self._reviewed(refund))
        self._sync_refund_order(order)
        self.assertFalse(refund.review_needed)
        self.assertIn('now matches', order.message_ids[:1].body)

    def test_a_refused_or_recent_refund_is_not_reviewed(self):
        order, intent = self._paid_order()
        self.answers = [{'state': 'failed', 'message': 'no'}]
        refused = self.env['vn.payment.refund'].browse(self._refund(order)['refund_id'])
        self.assertFalse(self._reviewed(refused))
        self.assertFalse(refused.review_checked)
        self.answers = [{'state': 'done', 'txn_id': 'T2'}]
        recent = self.env['vn.payment.refund'].browse(self._refund(order, uuid='ref-line-2')['refund_id'])
        self.env['vn.payment.refund']._cron_review_refunds()  # made just now: the POS may not have synced yet
        self.assertFalse(recent.review_checked)

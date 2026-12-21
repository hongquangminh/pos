from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

# PayOS order code 1793871453727 -> memo code POS453727 (see the PayOS adapter). The payos adapter is the one
# every install has, same as the tests of the base module.
ORDER_CODE = '1793871453727'
CODE = 'POS453727'


@tagged('post_install', '-at_install')
class TestReconcile(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('base.VND').active = True
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'payos',
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': 'key',
        })
        cls.journal = cls.env['account.journal'].search([
            ('type', '=', 'bank'), ('company_id', '=', cls.env.company.id)], limit=1)
        cls.method = cls.env['pos.payment.method'].create({
            'name': 'QR', 'use_payment_terminal': 'vn_qr', 'vn_payment_account_id': cls.account.id,
            'journal_id': cls.journal.id,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS', 'payment_method_ids': [(4, cls.method.id)]})
        cls.session = cls.env['pos.session'].create({'config_id': cls.config.id})
        cls.receivable = cls.env['account.account'].search([
            ('account_type', '=', 'asset_receivable'), ('company_ids', '=', cls.env.company.id)], limit=1)

    def _intent(self, ref=ORDER_CODE, amount=2000):
        return self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'session_id': self.session.id,
            'payment_method_id': self.method.id, 'amount': amount, 'paid_amount': amount, 'state': 'paid',
            'provider_ref': ref,
        })

    def _statement_line(self, label, amount=2000, days=0):
        return self.env['account.bank.statement.line'].create({
            'journal_id': self.journal.id, 'amount': amount, 'payment_ref': label,
            'date': fields.Date.today() + timedelta(days=days),
        })

    def _close_session_payment(self, amount):
        """What closing a POS session books for the method: one 'Combine' payment on the outstanding account."""
        payment = self.env['account.payment'].with_context(pos_payment=True).create({
            'amount': amount, 'journal_id': self.journal.id, 'payment_type': 'inbound',
            'destination_account_id': self.receivable.id, 'memo': 'Combine QR POS payments',
            'pos_payment_method_id': self.method.id, 'pos_session_id': self.session.id,
        })
        payment.action_post()
        return payment._seek_for_lines()[0]

    def test_memo_is_matched_and_session_payment_reconciled_in_parts(self):
        first, second = self._intent(), self._intent('1793871999999')
        st_first = self._statement_line(f"CS123 {CODE.lower()} chuyen tien")  # bank changed case and added text
        st_second = self._statement_line('POS-999 999')  # and punctuation
        outstanding = self._close_session_payment(4000)

        self.assertEqual((first | second)._reconcile_statements(), 2)

        self.assertEqual(first.statement_line_id, st_first)
        self.assertEqual(second.statement_line_id, st_second)
        self.assertTrue(all((st_first | st_second).mapped('is_reconciled')))
        self.assertTrue(outstanding.reconciled)

    def test_reconcile_action_needs_access_to_the_payments(self):
        # Public method, so any logged-in user can call it by RPC: it must not reconcile on their behalf.
        intent = self._intent()
        st_line = self._statement_line(CODE)
        self._close_session_payment(2000)
        cashier = new_test_user(self.env, 'vn_reconcile_cashier', groups='point_of_sale.group_pos_user')
        with self.assertRaises(AccessError):
            intent.with_user(cashier).action_reconcile_statements()
        self.assertFalse(st_line.is_reconciled)
        manager = new_test_user(self.env, 'vn_reconcile_manager', groups='point_of_sale.group_pos_manager')
        intent.with_user(manager).action_reconcile_statements()
        self.assertEqual(intent.statement_line_id, st_line)

    def test_first_statement_line_leaves_the_rest_of_the_payment_open(self):
        intent = self._intent()
        self._statement_line(CODE)
        outstanding = self._close_session_payment(4000)
        self.assertEqual(intent._reconcile_statements(), 1)
        self.assertEqual(outstanding.amount_residual, 2000)

    def test_split_payments_reconcile_with_the_entry_of_the_exact_amount(self):
        # Identify Customer: one payment per customer. The bigger one has the lower id, so a plain first fit takes it.
        big, exact = self._close_session_payment(5000), self._close_session_payment(2000)
        intent = self._intent()
        self._statement_line(CODE)
        self.assertEqual(intent._reconcile_statements(), 1)
        self.assertTrue(exact.reconciled)
        self.assertEqual(big.amount_residual, 5000)

    def test_nothing_is_matched_without_a_closed_session_payment(self):
        intent = self._intent()
        st_line = self._statement_line(CODE)
        self.assertEqual(intent._reconcile_statements(), 0)
        self.assertFalse(intent.statement_line_id)
        self._close_session_payment(2000)
        intent._cron_reconcile_statements()
        self.assertEqual(intent.statement_line_id, st_line)

    def test_wrong_amount_or_two_candidates_are_left_to_a_person(self):
        intent = self._intent()
        self._close_session_payment(2000)
        self._statement_line(CODE, amount=3000)
        self.assertEqual(intent._reconcile_statements(), 0)
        self._statement_line(CODE)
        self._statement_line(f"{CODE} again")
        self.assertEqual(intent._reconcile_statements(), 0)
        self.assertFalse(intent.statement_line_id)

    def test_a_statement_line_is_matched_once(self):
        first, second = self._intent(), self._intent('1793872453727')  # same last 6 digits, same memo code
        self._statement_line(CODE)
        self._close_session_payment(4000)
        self.assertEqual((first | second)._reconcile_statements(), 1)
        self.assertEqual(len((first | second).statement_line_id), 1)

    def test_a_line_posted_days_later_is_another_payment_with_a_recycled_code(self):
        intent = self._intent()
        self._statement_line(CODE, days=3)
        self._close_session_payment(2000)
        self.assertEqual(intent._reconcile_statements(), 0)
        st_line = self._statement_line(CODE, days=1)
        self.assertEqual(intent._reconcile_statements(), 1)
        self.assertEqual(intent.statement_line_id, st_line)

    def test_a_provider_that_does_not_pay_by_transfer_has_no_key(self):
        intent = self._intent()
        self.assertEqual(self.account._statement_keys(intent), [CODE])
        with patch('odoo.addons.pos_payment_vn_reconcile.models.vn_payment_account.BANK_TRANSFER_PROVIDERS', ()):
            self.assertEqual(self.account._statement_keys(intent), [])

    def test_cron_skips_a_journal_without_an_open_statement_line(self):
        intent = self._intent()
        self._close_session_payment(2000)
        with patch.object(type(intent), '_reconcile_statements', autospec=True) as reconcile:
            intent._cron_reconcile_statements()
            self.assertFalse(reconcile.call_args.args[0])
            self._statement_line(CODE)
            intent._cron_reconcile_statements()
            self.assertEqual(reconcile.call_args.args[0], intent)

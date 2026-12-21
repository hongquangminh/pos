import json
import logging
import re
from datetime import timedelta

from odoo import Command, _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# The bank may post the transfer a day before the intent timestamp (timezone) and a feed can lag for days.
STATEMENT_MARGIN = timedelta(days=1)
# A QR is paid within minutes: a line posted much later is another payment that happens to carry the same
# (recycled) memo code.
STATEMENT_MAX_LAG = timedelta(days=2)
RECONCILE_WINDOW = timedelta(days=60)
# Providers that pay by bank transfer, so the money shows on the statement with the memo code. MoMo, VNPay and
# ZaloPay settle to the merchant later, in one lump: their payments never match a line.
BANK_TRANSFER_PROVIDERS = ('payos', 'sepay', 'casso')


def _normalize(text):
    """Banks change case, spaces and punctuation of the memo; compare letters and digits only."""
    return re.sub(r'[^0-9A-Z]', '', (text or '').upper())


class VnPaymentIntent(models.Model):
    _inherit = 'vn.payment.intent'

    statement_line_id = fields.Many2one(
        'account.bank.statement.line', string="Bank Statement Line", copy=False, readonly=True,
        index='btree_not_null', ondelete='set null',
        help="The bank transaction this payment was matched with, then reconciled with the POS session payment.")
    statement_reconciled = fields.Boolean(related='statement_line_id.is_reconciled', string="Reconciled")

    _statement_line_uniq = models.Constraint(
        'unique(statement_line_id)', "This bank statement line is already matched with another QR payment.")

    def action_reconcile_statements(self):
        """Server action on the list: reconcile what can be reconciled now."""
        # Public method, so callable by RPC: apply the access rights and record rules (company, `user_ids`) of the
        # caller before sudo(), as the server action's group does not guard a direct call.
        self.check_access('read')
        done = self.sudo()._reconcile_statements()
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'type': 'success' if done else 'warning', 'sticky': False,
            'message': _("%(done)s of %(total)s QR payments reconciled with a bank statement line.",
                         done=done, total=len(self)),
        }}

    def _cron_reconcile_statements(self):
        now = fields.Datetime.now()
        intents = self.sudo().search([
            ('state', '=', 'paid'), ('statement_line_id', '=', False), ('session_id', '!=', False),
            ('create_date', '>', now - RECONCILE_WINDOW), ('account_id.provider', 'in', BANK_TRANSFER_PROVIDERS),
        ])
        # Nothing to match on a journal without an open statement line (the bank feed is often late or absent).
        open_journals = {journal.id for [journal] in self.env['account.bank.statement.line']._read_group(
            [('is_reconciled', '=', False), ('vn_intent_ids', '=', False)], ['journal_id'])}
        intents.filtered(lambda i: i.payment_method_id.journal_id.id in open_journals)._reconcile_statements()

    def _reconcile_statements(self):
        """Match each paid intent with the bank statement line that carries its memo code, then reconcile that
        line with the session's outstanding payment. Anything ambiguous is left for the accountant."""
        done = 0
        for intent in self.filtered(lambda i: i.state == 'paid' and not i.statement_line_id):
            try:
                with self.env.cr.savepoint():
                    done += intent.with_company(intent.account_id.company_id)._reconcile_statement()
            except Exception:  # noqa: BLE001 - one bad intent must not stop the others
                _logger.exception("VN payment reconcile failed for intent %s", intent.id)
        return done

    def _reconcile_statement(self):
        self.ensure_one()
        st_line = self._find_statement_line()
        # The outstanding payment only exists once the POS session is closed: try again on the next run.
        line = st_line and self._find_outstanding_line()
        if not line:
            return 0
        self._reconcile_lines(st_line, line)
        self.statement_line_id = st_line
        return 1

    def _find_statement_line(self):
        journal = self.payment_method_id.journal_id
        keys = [_normalize(key) for key in self.account_id._statement_keys(self) if key]
        if not journal or not keys or not self.paid_amount:
            return self.env['account.bank.statement.line']
        candidates = self.env['account.bank.statement.line'].search([
            ('journal_id', '=', journal.id), ('amount', '=', self.paid_amount), ('is_reconciled', '=', False),
            ('vn_intent_ids', '=', False), ('date', '>=', self.create_date.date() - STATEMENT_MARGIN),
            ('date', '<=', self.create_date.date() + STATEMENT_MAX_LAG),
        ])
        matches = candidates.filtered(lambda line: any(
            key in _normalize(f"{line.payment_ref} {line.ref} {json.dumps(line.transaction_details or '')}")
            for key in keys))
        # Two lines with the same memo code and amount: only a person can tell which one is ours.
        return matches if len(matches) == 1 else matches.browse()

    def _find_outstanding_line(self):
        """The debit line a POS session left on the outstanding account for this payment method."""
        payments = self.env['account.payment'].search([
            ('pos_session_id', '=', self.session_id.id), ('pos_payment_method_id', '=', self.payment_method_id.id),
            ('payment_type', '=', 'inbound'),
        ])
        lines = self.env['account.move.line']
        for payment in payments:
            lines |= payment._seek_for_lines()[0]
        lines = lines.filtered(lambda line: not line.reconciled and line.amount_residual >= self.paid_amount)
        # Split payments (Identify Customer) have one entry per payment: prefer the exact amount.
        lines = lines.sorted(lambda line: (line.amount_residual != self.paid_amount, line.id))
        return lines[:1]

    def _reconcile_lines(self, st_line, line):
        if hasattr(st_line, 'set_line_bank_statement_line'):
            # Enterprise bank reconciliation: also handles the partial amount and the review flags.
            st_line.set_line_bank_statement_line(line.ids)
            return
        # Community: swap the suspense line of the statement entry for the outstanding account, then reconcile.
        _liquidity, suspense, _other = st_line._seek_for_lines()
        if len(suspense) != 1:
            raise UserError(_("The statement line %s is not in a state that can be reconciled.", st_line.display_name))
        st_line.with_context(force_delete=True, skip_readonly_check=True).write({
            'line_ids': [Command.update(suspense.id, {'account_id': line.account_id.id})]})
        (suspense | line).reconcile()

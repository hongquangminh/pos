import json
import logging
import time
from datetime import timedelta

from odoo import _, api, fields, models, modules
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

# A refund the provider has not closed after this long is not asked again (the provider's portal has the truth).
RECHECK_WINDOW = timedelta(days=30)
# A refund is compared with the refund order of the POS once the POS had this long to sync it (a POS can work offline
# for a while); older refunds are not compared any more.
REVIEW_AFTER = timedelta(hours=6)
REVIEW_WINDOW = timedelta(days=30)


class VnPaymentRefund(models.Model):
    """Money sent back to the customer through the provider API, for one negative POS payment line.

    The row is written (and committed) *before* the provider is called: a refund cannot be rolled back, so a crash
    or a retry must find it. States: `pending` (sent, outcome not final or not known), `done`, `failed` (the provider
    refused: nothing was refunded), `manual` (the provider refused and the cashier transferred the money by hand).
    """
    _name = 'vn.payment.refund'
    _description = 'Vietnam QR Payment Refund'
    _order = 'id desc'

    intent_id = fields.Many2one('vn.payment.intent', required=True, index=True, ondelete='restrict')
    account_id = fields.Many2one(related='intent_id.account_id', store=True, index=True)
    config_id = fields.Many2one('pos.config', required=True, index=True)
    pos_line_uuid = fields.Char(index=True)
    pos_order_uuid = fields.Char()
    pos_order_ref = fields.Char()
    pos_order_id = fields.Many2one('pos.order', ondelete='set null')
    pos_payment_id = fields.Many2one('pos.payment', ondelete='set null')
    amount = fields.Integer(required=True, help="VND, no minor unit.")
    state = fields.Selection([
        ('pending', 'Pending'),
        ('done', 'Done'),
        ('failed', 'Failed'),
        ('manual', 'Done by hand'),
    ], default='pending', required=True, index=True)
    provider_ref = fields.Char(index=True, help="The id of this refund request at the provider.")
    provider_txn_id = fields.Char()
    message = fields.Text(help="What the provider answered, or why the outcome is unknown.")
    raw_payload = fields.Text()
    last_checked = fields.Datetime()
    session_id = fields.Many2one('pos.session', index='btree_not_null', ondelete='set null',
                                 help="The open session of the Point of Sale when the refund was made.")
    # `pos_refund` runs before the refund order exists on the server, so it cannot require one: the refund is
    # compared with the refund order afterwards (`_cron_review_refunds`), and a mismatch is flagged for a manager.
    review_checked = fields.Boolean(copy=False, help="Compared with the refund order of the Point of Sale.")
    review_needed = fields.Boolean(
        string="Needs Review", copy=False, index=True,
        help="No refund order of the Point of Sale matches this refund: a manager should look at it.")
    review_note = fields.Char(string="Review Reason", copy=False)

    _provider_ref_uniq = models.Constraint(
        'unique(account_id, provider_ref)', "This provider reference is already used.")

    # ---- POS RPC entry points -------------------------------------------------

    @api.model
    def _pos_refund_target(self, payment_method_id, config_id, amount):
        """The checks every `pos_refund*` call starts with, as the caller. Returns `(config, method, account, amount)`
        where config and method are in sudo mode and the amount is a positive integer."""
        self.env['vn.payment.intent']._check_pos_user()
        config = self.env['pos.config'].browse(config_id).exists()
        config.check_access('read')  # as the caller: sudo() below would skip the store/company rules
        config = config.sudo()
        method = self.env['pos.payment.method'].sudo().browse(payment_method_id).exists()
        if not config or method not in config.payment_method_ids:
            raise AccessError(_("This payment method is not available on this Point of Sale."))
        account = method.vn_payment_account_id
        if method.use_payment_terminal != 'vn_qr' or not account:
            raise UserError(_("This payment method is not configured for Vietnam QR."))
        account._vn_check_user()
        amount = int(round(amount))
        if amount <= 0:
            raise UserError(_("The amount to refund must be positive."))
        return config, method, account, amount

    @api.model
    def pos_refund(self, payment_method_id, config_id, line_uuid, order_uuid, order_ref, amount, origin_order_ids):
        """Refund `amount` (positive) of a refund line through the provider.

        Answers `{'state': 'manual'}` when the provider has no refund API (the cashier transfers by hand), else
        `{'state': 'done'|'pending'|'failed', 'message', 'refund_id'}`. A refusal is an answer, not an error: the
        cashier can then choose to transfer by hand.
        """
        config, method, account, amount = self._pos_refund_target(payment_method_id, config_id, amount)
        if not account._refund_supported():
            return {'state': 'manual'}

        # The line uuid survives a browser reload: a retry after F5 gets the refund already made, never a second one.
        done = self._find_done(config, line_uuid)
        if done:
            return done._pos_payload()

        intent = self._find_intent(account, origin_order_ids or [], amount)
        # A double click can have refunded this line while we waited for the lock, which also used up the intent:
        # that answer must come before "nothing left to refund", or the cashier is told to transfer by hand again.
        done = self._find_done(config, line_uuid)
        if done:
            return done._pos_payload()
        if not intent:
            return {'state': 'failed', 'refund_id': False, 'message': _(
                "No QR payment of the original order has %s left to refund through the gateway.", amount)}
        refund = self.sudo().create({
            'intent_id': intent.id, 'config_id': config.id, 'session_id': config.current_session_id.id,
            'pos_line_uuid': line_uuid, 'pos_order_uuid': order_uuid, 'pos_order_ref': order_ref, 'amount': amount,
            'provider_ref': account._refund_new_ref(),
        })
        self._commit()
        refund._send()
        # origin_order_ids comes from the browser: leave the name of whoever refunded on the original order.
        intent.pos_order_id.sudo().message_post(
            body=_("%(user)s refunded %(amount)s through %(method)s for the refund order %(order)s (%(state)s).",
                   user=self.env.user.name, amount=amount, method=method.name, order=order_ref,
                   state=refund.state),
            author_id=self.env.user.partner_id.id)
        self._commit()
        return refund._pos_payload()

    @api.model
    def _commit(self):
        """A commit in an RPC, because the provider call cannot be rolled back and the refund row must survive a crash
        or a lost answer (core does the same, and skips it under test). Upgrade to a queue job if Odoo offers one."""
        if not modules.module.current_test:
            self.env.cr.commit()

    @api.model
    def pos_refund_manual(self, refund_id):
        """The provider refused and the cashier transferred the money by hand: keep the trace."""
        self.env['vn.payment.intent']._check_pos_user()
        refund = self.sudo().browse(refund_id).exists()
        if not refund:
            raise UserError(_("Refund not found."))
        refund.config_id.with_user(self.env.user).check_access('read')
        refund.account_id._vn_check_user()
        if refund.state == 'failed':
            refund.state = 'manual'
            refund._post_manual_note()
        return True

    @api.model
    def pos_refund_record_manual(self, payment_method_id, config_id, line_uuid, order_uuid, order_ref, amount,
                                 origin_order_ids):
        """The provider has no refund API and the cashier transferred the money by hand: keep the trace (a `manual`
        row, a note on the original order). Same arguments as `pos_refund`; answers the refund id, or False when no
        paid QR payment of the original order has `amount` left, so there is nothing to attach the trace to."""
        config, method, account, amount = self._pos_refund_target(payment_method_id, config_id, amount)
        if account._refund_supported():
            raise UserError(_("This provider refunds through its API: use the refund request of the POS."))
        # A retry after a reload finds the row already made.
        done = self._find_done(config, line_uuid)
        if done:
            return done.id
        intent = self._find_intent(account, origin_order_ids or [], amount)
        done = self._find_done(config, line_uuid)  # a double click can have recorded it while we waited for the lock
        if done:
            return done.id
        if not intent:
            return False
        refund = self.sudo().create({
            'intent_id': intent.id, 'config_id': config.id, 'session_id': config.current_session_id.id,
            'pos_line_uuid': line_uuid, 'pos_order_uuid': order_uuid, 'pos_order_ref': order_ref, 'amount': amount,
            'state': 'manual',
            'provider_ref': account._refund_new_ref(),
            'message': _("Transferred by hand, confirmed by %s.", self.env.user.name),
        })
        refund._post_manual_note()
        return refund.id

    def _post_manual_note(self):
        """Leave the name of whoever confirmed the transfer on the original order (it comes from the browser)."""
        self.ensure_one()
        self.intent_id.pos_order_id.sudo().message_post(
            body=_("%(user)s transferred %(amount)s back to the customer by hand for the refund order %(order)s "
                   "(%(account)s).", user=self.env.user.name, amount=self.amount, order=self.pos_order_ref or '',
                   account=self.account_id.name),
            author_id=self.env.user.partner_id.id)

    @api.model
    def _find_done(self, config, line_uuid):
        return self.sudo().search([
            ('config_id', '=', config.id), ('pos_line_uuid', '=', line_uuid),
            ('state', 'in', ('pending', 'done', 'manual')),
        ], limit=1)

    @api.model
    def _find_intent(self, account, order_ids, amount):
        """The paid QR payment of the original order that can still give `amount` back (locked)."""
        intents = self.env['vn.payment.intent'].sudo().search([
            ('account_id', '=', account.id), ('state', '=', 'paid'), ('pos_order_id', 'in', order_ids),
        ], order='id')
        for intent in intents:
            intent._lock()  # two cashiers cannot refund the same money at once
            if intent.paid_amount - intent.refunded_amount >= amount:
                return intent
        return self.env['vn.payment.intent']

    def _pos_payload(self):
        self.ensure_one()
        return {'state': self.state, 'message': self.message, 'refund_id': self.id}

    # ---- provider call --------------------------------------------------------

    def _send(self):
        self.ensure_one()
        try:
            result = self.account_id._refund_payment(self)
        except Exception as error:  # noqa: BLE001 - the request may have reached the provider: never call it failed
            _logger.exception("VN payment refund %s: provider call failed", self.id)
            result = {'state': 'pending', 'message': _(
                "The answer of the provider is unknown (%s). Check this refund in the provider's portal.", error)}
        self._apply(result)

    def _apply(self, result):
        """Record the answer of the provider for a pending refund. `result`: see `_refund_payment`."""
        self.ensure_one()
        values = {'last_checked': fields.Datetime.now(), 'message': result.get('message')}
        if result.get('txn_id'):
            values['provider_txn_id'] = result['txn_id']
        if result.get('payload'):
            values['raw_payload'] = json.dumps(result['payload'])
        previous = self.state
        values['state'] = result['state'] if result['state'] in ('done', 'failed') else 'pending'
        self.write(values)
        if previous == 'pending' and self.state == 'failed' and self.pos_order_id:
            # The refund line was accepted (pending) and the provider refused it later: someone must pay the customer.
            self.pos_order_id.message_post(body=_(
                "The refund of %(amount)s through %(provider)s failed: %(message)s",
                amount=self.amount, provider=self.account_id.provider, message=self.message or ''))

    @api.model
    def _cron_poll_refunds(self):
        """Close the refunds a provider confirms later (asynchronous refunds)."""
        now = fields.Datetime.now()
        pending = self.sudo().search([('state', '=', 'pending'), ('create_date', '>', now - RECHECK_WINDOW)])
        for refund in pending:
            try:
                with self.env.cr.savepoint():
                    refund._apply(refund.account_id._query_refund(refund))
            except UserError as error:  # provider down: expected, asked again at the next run
                _logger.warning("VN payment refund poll: provider query failed for refund %s: %s", refund.id, error)
            except Exception:  # noqa: BLE001 - one bad refund must not stop the others
                _logger.exception("VN payment refund poll failed for refund %s", refund.id)


    # ---- review against the refund order -------------------------------------

    def _review_issue(self):
        """Why no refund order of the POS matches this refund, or False when one does."""
        self.ensure_one()
        payment = self.pos_payment_id
        if not payment:
            return _("No refund order of the Point of Sale holds this refund.")
        order = payment.pos_order_id
        if int(round(-payment.amount)) != self.amount:
            return _("The refund order %(order)s shows %(shown)s, the refund sent %(sent)s.",
                     order=order.name, shown=int(round(-payment.amount)), sent=self.amount)
        origin = self.intent_id.pos_order_id
        if origin and origin not in order.lines.refunded_orderline_id.order_id:
            return _("The refund order %(order)s does not refund %(origin)s, the order this QR payment paid.",
                     order=order.name, origin=origin.name)
        return False

    def _review(self):
        """Compare each refund with its refund order; flag a mismatch, clear a flag a late sync resolved."""
        for refund in self:
            issue = refund._review_issue()
            was_flagged = refund.review_needed
            refund.write({'review_checked': True, 'review_needed': bool(issue), 'review_note': issue or False})
            if issue and not was_flagged:
                refund._flag_for_review(issue)
            elif was_flagged and not issue:
                refund.intent_id.pos_order_id.message_post(body=_(
                    "The QR refund %(ref)s of %(amount)s now matches the refund order %(order)s.",
                    ref=refund.provider_ref, amount=refund.amount, order=refund.pos_order_id.name))

    def _flag_for_review(self, issue):
        """Tell the managers: a note on the paid order, a to-do on the session for each POS manager of the company
        but the user who refunded (the one the review is about)."""
        self.ensure_one()
        message = _("The QR refund %(ref)s of %(amount)s made by %(user)s on %(config)s needs a review: %(issue)s",
                    ref=self.provider_ref, amount=self.amount, user=self.create_uid.name, config=self.config_id.name,
                    issue=issue)
        self.intent_id.pos_order_id.message_post(body=message)
        session = self.session_id or self.env['pos.session'].search(
            [('config_id', '=', self.config_id.id)], order='id desc', limit=1)
        if not session:
            return
        company = self.config_id.company_id
        managers = self.env.ref('point_of_sale.group_pos_manager').all_user_ids.filtered(
            lambda user: user.active and not user.share and company in user.company_ids) - self.create_uid
        for manager in managers:
            session.activity_schedule(
                'mail.mail_activity_data_todo', user_id=manager.id,
                summary=_("Review QR refund %s", self.provider_ref), note=message)

    @api.model
    def _cron_review_refunds(self):
        """Compare the refunds sent through a gateway (or by hand) with the refund orders the POS synced."""
        now = fields.Datetime.now()
        refunds = self.sudo().search([
            ('review_checked', '=', False), ('state', 'in', ('pending', 'done', 'manual')),
            ('create_date', '<', now - REVIEW_AFTER), ('create_date', '>', now - REVIEW_WINDOW),
        ])
        for refund in refunds:
            try:
                with self.env.cr.savepoint():
                    refund._review()
            except Exception:  # noqa: BLE001 - one bad refund must not stop the others
                _logger.exception("VN payment refund review failed for refund %s", refund.id)


class VnPaymentIntent(models.Model):
    _inherit = 'vn.payment.intent'

    refund_ids = fields.One2many('vn.payment.refund', 'intent_id')
    refunded_amount = fields.Integer(
        compute='_compute_refunded_amount', help="Refunded through the provider (or by hand), not yet failed.")

    @api.depends('refund_ids.amount', 'refund_ids.state')
    def _compute_refunded_amount(self):
        for intent in self:
            intent.refunded_amount = sum(r.amount for r in intent.refund_ids if r.state != 'failed')


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    # Adapter hooks for refunds. An adapter whose provider can send money back overrides the three of them,
    # each one checks `self.provider` and falls back to super().

    def _refund_supported(self):
        """True when `_refund_payment` can send money back through the provider API."""
        return False

    def _refund_new_ref(self):
        """The id of a refund request at the provider (unique per account)."""
        return f"R{int(time.time() * 1000)}"

    def _refund_payment(self, refund):
        """Ask the provider to send `refund.amount` of `refund.intent_id` back to the customer.

        Return `{'state': 'done'|'pending'|'failed', 'txn_id': str|None, 'message': str|None, 'payload': dict|None}`:
        `done` when the provider confirms, `failed` when it refuses (nothing was refunded), `pending` when it
        accepted and will confirm later. Raise only when the outcome is unknown (the call may have reached it).
        """
        raise NotImplementedError(self.provider)

    def _query_refund(self, refund):
        """Same answer as `_refund_payment`, for a refund that is still `pending`."""
        return {'state': 'pending'}

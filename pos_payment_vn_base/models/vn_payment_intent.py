import base64
import io
import json
import logging
from datetime import timedelta

import qrcode
import qrcode.image.svg
from odoo import _, api, fields, models, modules
from odoo.exceptions import AccessError, UserError

from .vn_payment_account import VnProviderDown

_logger = logging.getLogger(__name__)

# The PayOS link itself expires after 15 min (see the adapter); keep a grace period before we call the intent expired.
# shortcut: fixed values, make them fields on the account if stores need different ones.
EXPIRE_AFTER = timedelta(minutes=30)
RECHECK_CLOSED_EVERY = timedelta(hours=6)
RECHECK_CLOSED_WINDOW = timedelta(days=3)


class VnPaymentIntent(models.Model):
    """One QR payment attempt for one POS payment line. The webhook (or the cron fallback)
    is the only thing that can turn it into `paid`; the POS client only observes."""
    _name = 'vn.payment.intent'
    _description = 'Vietnam QR Payment Intent'
    _order = 'id desc'

    account_id = fields.Many2one('vn.payment.account', required=True, index=True, ondelete='restrict')
    config_id = fields.Many2one('pos.config', required=True, index=True)
    payment_method_id = fields.Many2one('pos.payment.method')
    session_id = fields.Many2one('pos.session')
    # The order and payment line only exist in the browser when the QR is requested, so they are
    # identified by uuid and linked to the real records when the POS syncs them (see pos_payment.py).
    pos_line_uuid = fields.Char(index=True)
    pos_order_uuid = fields.Char()
    pos_order_ref = fields.Char()
    pos_order_id = fields.Many2one('pos.order', ondelete='set null')
    pos_payment_id = fields.Many2one('pos.payment', ondelete='set null')
    amount = fields.Integer(required=True, help="VND, no minor unit.")
    state = fields.Selection([
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('cancelled', 'Cancelled'),
        ('expired', 'Expired'),
        ('mismatch', 'Mismatch'),  # money arrived but not as expected: needs a person
    ], default='pending', required=True, index=True)
    provider_ref = fields.Char(index=True)
    provider_txn_id = fields.Char()
    checkout_url = fields.Char()
    qr_code = fields.Char(help="EMVCo / VietQR payload string.")
    paid_amount = fields.Integer()
    raw_payload = fields.Text()
    last_checked = fields.Datetime(help="Last time the provider was asked about this intent.")

    _provider_ref_uniq = models.Constraint(
        'unique(account_id, provider_ref)', "This provider reference is already used.")
    _provider_txn_uniq = models.Constraint(
        'unique(account_id, provider_txn_id)', "This provider transaction was already recorded.")

    # ---- POS RPC entry points -------------------------------------------------

    @api.model
    def _check_pos_user(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only Point of Sale users can use this."))

    @api.model
    def pos_create(self, payment_method_id, config_id, line_uuid, order_uuid, order_ref, amount):
        self._check_pos_user()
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
        if config.currency_id.name != 'VND':
            raise UserError(_("Vietnam QR payments require the Point of Sale currency to be VND."))
        amount = int(round(amount))
        if amount <= 0:
            raise UserError(_("The amount to pay must be positive."))

        # The line uuid survives a browser reload, so a retry after F5 gets the same QR, or the
        # already-paid answer, instead of a second charge.
        for old in self.sudo().search([
            ('config_id', '=', config.id), ('pos_line_uuid', '=', line_uuid), ('state', 'in', ('pending', 'paid')),
        ]):
            if old.amount == amount:
                return old._pos_payload(with_qr=True)
            old._cancel()  # only a pending one; the provider may answer that the customer has just paid it
            if old.state == 'paid':
                raise UserError(_("This line was already paid by QR for a different amount."))
        intent = self.sudo().create({
            'account_id': account.id,
            'config_id': config.id,
            'session_id': config.current_session_id.id,
            'payment_method_id': method.id,
            'pos_line_uuid': line_uuid,
            'pos_order_uuid': order_uuid,
            'pos_order_ref': order_ref,
            'amount': amount,
        })
        account._create_payment(intent)
        return intent._pos_payload(with_qr=True)

    @api.model
    def pos_get_state(self, intent_id):
        self._check_pos_user()
        intent = self.sudo().browse(intent_id).exists()
        if not intent:
            raise UserError(_("Payment not found."))
        intent.config_id.with_user(self.env.user).check_access('read')
        intent.account_id._vn_check_user()
        return intent._pos_payload()

    @api.model
    def pos_cancel(self, intent_id):
        self.pos_get_state(intent_id)  # access check
        self.sudo().browse(intent_id)._cancel()
        return self.pos_get_state(intent_id)

    @api.model
    def pos_cancel_line(self, config_id, line_uuid):
        """Cancel by line uuid, for when the browser lost the intent id (reload)."""
        self._check_pos_user()
        self.env['pos.config'].browse(config_id).check_access('read')
        line = [('config_id', '=', config_id), ('pos_line_uuid', '=', line_uuid)]
        self.sudo().search(line).account_id._vn_check_user()
        self.sudo().search(line + [('state', '=', 'pending')])._cancel()
        # False when the customer paid (before or during the cancel): the client must keep the line.
        return not self.sudo().search_count(line + [('state', '=', 'paid')])

    @api.model
    def pos_check(self, intent_id):
        """'Check now' button: ask the provider instead of waiting for the webhook or the cron."""
        self.pos_get_state(intent_id)  # access check
        intent = self.sudo().browse(intent_id)
        if intent.state == 'pending':
            intent._apply_query()
        return intent._pos_payload()

    @api.model
    def _find_by_ref(self, account, provider_ref):
        """The intent of `account` that a provider message names, or an empty recordset."""
        if not provider_ref:
            return self.browse()
        return self.sudo().search([('account_id', '=', account.id), ('provider_ref', '=', provider_ref)], limit=1)

    def _pos_payload(self, with_qr=False):
        """What the POS reads. The QR is drawn once, by `pos_create`: the state polls (every 3 s) do not use it."""
        self.ensure_one()
        payload = {'id': self.id, 'state': self.state, 'amount': self.amount, 'order_ref': self.pos_order_ref}
        if with_qr:
            payload['qr_image'] = self._qr_data_uri()
        return payload

    def _qr_data_uri(self):
        """Inline SVG, so the POS needs neither `/report/barcode` nor reportlab's Cairo backend."""
        if not self.qr_code:
            return False
        buffer = io.BytesIO()
        qrcode.make(self.qr_code, image_factory=qrcode.image.svg.SvgPathImage).save(buffer)
        return 'data:image/svg+xml;base64,' + base64.b64encode(buffer.getvalue()).decode()

    # ---- state changes --------------------------------------------------------

    def _notify_pos(self):
        for intent in self:
            # No secret on the bus: the client reacts by calling pos_get_state.
            # The method id lets a terminal ignore the other QR methods of the same POS without an RPC.
            intent.config_id.sudo()._notify(
                'VN_PAYMENT_UPDATE', {'id': intent.id, 'pm_id': intent.payment_method_id.id})

    def _lock(self):
        """Serialize every state change of one intent (webhook, cancel, poll, cron run in different transactions)."""
        self.ensure_one()
        self.env.cr.execute("SELECT 1 FROM vn_payment_intent WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset()

    # Allowed transitions (everything else is ignored, never overwritten):
    #   pending -> paid        webhook / query, amount equal
    #   pending -> mismatch    webhook / query, amount different
    #   pending -> cancelled   cashier cancel, or provider says cancelled
    #   pending -> expired     cron, after EXPIRE_AFTER
    #   cancelled|expired|mismatch|paid + another provider transaction -> a new `mismatch` row
    #   (money that arrives after the intent was closed is real: it must stay visible)
    def _close(self, state):
        """pending -> cancelled|expired. Returns False when a concurrent webhook won the race."""
        self._lock()
        if self.state != 'pending':
            return False
        self.write({'state': state, 'last_checked': fields.Datetime.now()})
        self._notify_pos()
        return True

    def _mark_paid(self, txn_id, amount, payload=None):
        """Idempotent per provider transaction. Called by the webhook and by the cron fallback."""
        self.ensure_one()
        self._lock()
        if self.provider_txn_id and txn_id and self.provider_txn_id != txn_id:
            # A second transfer on the same payment link: not a replay, keep it visible for a person.
            self._record_extra_transfer(txn_id, amount, payload)
            return
        if self.state != 'pending':
            if txn_id and not self.provider_txn_id and self.paid_amount == amount:
                # Found earlier by the query API (no transaction id there): this webhook only names it.
                self.provider_txn_id = txn_id
            elif not self.paid_amount:
                # Closed (cancelled/expired) before the money arrived.
                self.write({'state': 'mismatch', 'provider_txn_id': txn_id, 'paid_amount': amount,
                            'raw_payload': json.dumps(payload) if payload else False})
                self._notify_pos()
            elif txn_id:
                # The query found one transfer (no id there); this is another one, with another amount.
                self._record_extra_transfer(txn_id, amount, payload)
            return
        self.write({
            'state': 'paid' if amount == self.amount else 'mismatch',
            'provider_txn_id': txn_id,
            'paid_amount': amount,
            'raw_payload': json.dumps(payload) if payload else False,
        })
        self._notify_pos()

    def _record_extra_transfer(self, txn_id, amount, payload):
        dup = self.search([('account_id', '=', self.account_id.id), ('provider_txn_id', '=', txn_id)], limit=1)
        if dup:
            return  # replay of that extra transfer
        extra = self.create({
            'account_id': self.account_id.id, 'config_id': self.config_id.id,
            'session_id': self.session_id.id, 'payment_method_id': self.payment_method_id.id,
            'pos_order_uuid': self.pos_order_uuid, 'pos_order_ref': self.pos_order_ref,
            'pos_order_id': self.pos_order_id.id, 'amount': self.amount, 'state': 'mismatch',
            'provider_ref': f"{self.provider_ref}#{txn_id}", 'provider_txn_id': txn_id,
            'paid_amount': amount, 'raw_payload': json.dumps(payload) if payload else False,
        })
        extra._notify_pos()
        return extra

    def _cancel(self):
        for intent in self.filtered(lambda i: i.state == 'pending'):
            try:
                intent.account_id._cancel_payment(intent)
            except UserError:
                # The provider refused (already paid, link expired): trust its status over our intent.
                try:
                    intent._apply_query()
                except UserError:
                    pass  # provider unreachable: the cashier must still be able to cancel
            # No-op when the query above found the money or a concurrent webhook won the race.
            intent._close('cancelled')

    def _apply_query(self):
        self.ensure_one()
        self.last_checked = fields.Datetime.now()  # before the query: a failing provider is not asked again at once
        result = self.account_id._query_payment(self)
        if result.get('paid'):
            self._mark_paid(result.get('txn_id'), result['amount'])
        elif result.get('cancelled'):
            self._close('cancelled')

    @api.model
    def _commit_poll(self):
        """Commit between two intents of the polling cron, reporting progress to the cron. Skipped under
        test, where a cursor cannot be committed (core does the same)."""
        if not modules.module.current_test:
            self.env['ir.cron']._commit_progress(1)

    @api.model
    def _cron_poll_pending(self):
        """Safety net for lost webhooks (provider retries are bounded)."""
        now = fields.Datetime.now()
        self = self.with_context(vn_poll_cache={})  # one transfer walk per account, see _vn_walk_once
        pending = self.sudo().search([('state', '=', 'pending')])
        # Closed intents are re-checked a few times: the customer may still have paid a QR we gave up on.
        closed = self.sudo().search([
            ('state', 'in', ('cancelled', 'expired')), ('create_date', '>', now - RECHECK_CLOSED_WINDOW),
            '|', ('last_checked', '=', False), ('last_checked', '<', now - RECHECK_CLOSED_EVERY),
        ])
        down = set()  # accounts whose provider did not answer: one timeout per account and run, not one per intent
        for intent in (pending | closed).sorted('create_date'):  # oldest first, see account._vn_walk_once
            # A commit per intent: the row locks taken by one query must not block webhooks and cashier buttons
            # until the slowest provider call of the whole run has answered.
            try:
                with self.env.cr.savepoint():
                    try:
                        if intent.account_id.id not in down:
                            intent._apply_query()
                    except UserError as error:
                        # Provider down or key revoked: expected, and the intent must still expire.
                        _logger.warning("VN payment poll: provider query failed for intent %s: %s", intent.id, error)
                        if isinstance(error, VnProviderDown):
                            down.add(intent.account_id.id)
                    if intent.state == 'pending' and intent.create_date < now - EXPIRE_AFTER:
                        intent._close('expired')
            except Exception:  # noqa: BLE001 - one bad intent must not stop the others
                _logger.exception("VN payment poll failed for intent %s", intent.id)
            self._commit_poll()

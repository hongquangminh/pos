import json
import logging
from datetime import timedelta
from urllib.parse import quote

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

# shortcut: a pending intent is expired after a fixed day, make it a field on the account if stores need different values.
EXPIRE_AFTER = timedelta(days=1)


class VnPaymentIntent(models.Model):
    """One QR payment attempt for one POS payment line. The webhook (or the cron fallback)
    is the only thing that can turn it into `paid`; the POS client only observes."""
    _name = 'vn.payment.intent'
    _description = 'Vietnam QR Payment Intent'
    _order = 'id desc'

    account_id = fields.Many2one('vn.payment.account', required=True, index=True, ondelete='restrict')
    config_id = fields.Many2one('pos.config', required=True, index=True)
    payment_method_id = fields.Many2one('pos.payment.method')
    pos_line_uuid = fields.Char(index=True)
    pos_order_ref = fields.Char()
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
    def pos_create(self, payment_method_id, config_id, line_uuid, order_ref, amount):
        self._check_pos_user()
        config = self.env['pos.config'].sudo().browse(config_id).exists()
        method = self.env['pos.payment.method'].sudo().browse(payment_method_id).exists()
        if not config or method not in config.payment_method_ids:
            raise AccessError(_("This payment method is not available on this Point of Sale."))
        account = method.vn_payment_account_id
        if method.use_payment_terminal != 'vn_qr' or not account:
            raise UserError(_("This payment method is not configured for Vietnam QR."))
        if config.currency_id.name != 'VND':
            raise UserError(_("Vietnam QR payments require the Point of Sale currency to be VND."))
        amount = int(round(amount))
        if amount <= 0:
            raise UserError(_("The amount to pay must be positive."))

        for old in self.sudo().search([
            ('config_id', '=', config.id), ('pos_line_uuid', '=', line_uuid), ('state', '=', 'pending'),
        ]):
            if old.amount == amount:
                return old._pos_payload()  # client retry: same QR
            old._cancel()
        intent = self.sudo().create({
            'account_id': account.id,
            'config_id': config.id,
            'payment_method_id': method.id,
            'pos_line_uuid': line_uuid,
            'pos_order_ref': order_ref,
            'amount': amount,
        })
        account._create_payment(intent)
        return intent._pos_payload()

    @api.model
    def pos_get_state(self, intent_id):
        self._check_pos_user()
        intent = self.sudo().browse(intent_id).exists()
        if not intent:
            raise UserError(_("Payment not found."))
        intent.config_id.with_user(self.env.user).check_access('read')
        return intent._pos_payload()

    @api.model
    def pos_cancel(self, intent_id):
        self.pos_get_state(intent_id)  # access check
        self.sudo().browse(intent_id)._cancel()
        return self.pos_get_state(intent_id)

    def _pos_payload(self):
        self.ensure_one()
        qr_image = False
        if self.qr_code:
            qr_image = f"/report/barcode/?barcode_type=QR&value={quote(self.qr_code, safe='')}&width=256&height=256"
        return {'id': self.id, 'state': self.state, 'amount': self.amount, 'qr_image': qr_image}

    # ---- state changes --------------------------------------------------------

    def _notify_pos(self):
        for intent in self:
            # No secret on the bus: the client reacts by calling pos_get_state.
            intent.config_id.sudo()._notify('VN_PAYMENT_UPDATE', {'id': intent.id})

    def _mark_paid(self, txn_id, amount, payload=None):
        """Idempotent. Called by the webhook and by the cron fallback."""
        self.ensure_one()
        self.env.cr.execute("SELECT 1 FROM vn_payment_intent WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(['state'])
        if self.state == 'paid':
            return
        # A payment landing on a cancelled/expired intent is real money: keep it visible.
        ok = self.state == 'pending' and amount == self.amount
        self.write({
            'state': 'paid' if ok else 'mismatch',
            'provider_txn_id': txn_id,
            'paid_amount': amount,
            'raw_payload': json.dumps(payload) if payload else False,
        })
        self._notify_pos()

    def _cancel(self):
        for intent in self.filtered(lambda i: i.state == 'pending'):
            try:
                intent.account_id._cancel_payment(intent)
            except UserError:
                # The provider refused (e.g. already paid): trust its status over our intent.
                intent._apply_query()
                continue
            intent.state = 'cancelled'
            intent._notify_pos()

    def _apply_query(self):
        self.ensure_one()
        result = self.account_id._query_payment(self)
        if result.get('paid'):
            self._mark_paid(result.get('txn_id') or self.provider_ref, result['amount'])
        elif result.get('cancelled') and self.state == 'pending':
            self.state = 'cancelled'
            self._notify_pos()

    @api.model
    def _cron_poll_pending(self):
        """Safety net for lost webhooks (provider retries are bounded)."""
        limit = fields.Datetime.now() - EXPIRE_AFTER
        for intent in self.sudo().search([('state', '=', 'pending')]):
            try:
                with self.env.cr.savepoint():
                    intent._apply_query()
                    if intent.state == 'pending' and intent.create_date < limit:
                        intent.state = 'expired'
                        intent._notify_pos()
            except Exception:  # noqa: BLE001 - one bad intent must not stop the others
                _logger.exception("VN payment poll failed for intent %s", intent.id)

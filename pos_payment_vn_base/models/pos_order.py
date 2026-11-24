from odoo import _, models
from odoo.exceptions import UserError


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def action_pos_order_paid(self):
        self._check_vn_qr_payments()
        return super().action_pos_order_paid()

    def _check_vn_qr_payments(self):
        """The client says the line is paid; trust only a paid intent for that exact line.
        Refund lines (negative) have no intent: the money goes back through the provider (`vn.payment.refund`)
        or by a manual transfer."""
        for order in self:
            for payment in order.payment_ids:
                if (payment.payment_method_id.use_payment_terminal != 'vn_qr'
                        or payment.amount <= 0 or payment.is_change):
                    continue
                # Bound to this config and to this payment (or not yet linked): a replayed uuid
                # or a transfer already used by another order cannot pay a second order.
                intent = payment.uuid and self.env['vn.payment.intent'].sudo().search([
                    ('pos_line_uuid', '=', payment.uuid), ('state', '=', 'paid'),
                    ('config_id', '=', order.config_id.id), ('amount', '=', int(round(payment.amount))),
                    # The money arrived in the account of that method: another QR method of the POS (another bank
                    # account) cannot claim it, or the session books it on the wrong journal.
                    ('payment_method_id', '=', payment.payment_method_id.id),
                    ('pos_payment_id', 'in', (False, payment.id)),
                ], limit=1)
                if not intent:
                    raise UserError(_(
                        "Order %(order)s: the QR payment of %(amount)s has no confirmed transfer. "
                        "Use another payment method or wait for the confirmation.",
                        order=order.name, amount=payment.amount))
                intent.write({'pos_payment_id': payment.id, 'pos_order_id': order.id})

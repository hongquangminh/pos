from odoo import _, models
from odoo.exceptions import UserError


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def action_pos_order_paid(self):
        self._check_vn_qr_payments()
        return super().action_pos_order_paid()

    def _check_vn_qr_payments(self):
        """The client says the line is paid; trust only a paid intent for that exact line.
        Refund lines (negative) are transferred back by hand in phase 1 and have no intent."""
        for order in self:
            for payment in order.payment_ids:
                if (payment.payment_method_id.use_payment_terminal != 'vn_qr'
                        or payment.amount <= 0 or payment.is_change):
                    continue
                paid = self.env['vn.payment.intent'].sudo().search_count([
                    ('pos_line_uuid', '=', payment.uuid), ('state', '=', 'paid'),
                    ('amount', '=', int(round(payment.amount))),
                ])
                if not paid:
                    raise UserError(_(
                        "Order %(order)s: the QR payment of %(amount)s has no confirmed transfer. "
                        "Use another payment method or wait for the confirmation.",
                        order=order.name, amount=payment.amount))

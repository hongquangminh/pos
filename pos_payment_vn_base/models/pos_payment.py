from odoo import api, models


class PosPayment(models.Model):
    _inherit = 'pos.payment'

    @api.model_create_multi
    def create(self, vals_list):
        payments = super().create(vals_list)
        by_uuid = {p.uuid: p for p in payments if p.uuid}
        if by_uuid:
            # Link the QR attempts to the real payment/order once the POS has synced them.
            intents = self.env['vn.payment.intent'].sudo().search([
                ('pos_line_uuid', 'in', list(by_uuid)), ('pos_payment_id', '=', False),
            ])
            for intent in intents:
                payment = by_uuid[intent.pos_line_uuid]
                intent.write({'pos_payment_id': payment.id, 'pos_order_id': payment.pos_order_id.id})
            refunds = self.env['vn.payment.refund'].sudo().search([
                ('pos_line_uuid', 'in', list(by_uuid)), ('pos_payment_id', '=', False),
            ])
            for refund in refunds:
                payment = by_uuid[refund.pos_line_uuid]
                refund.write({'pos_payment_id': payment.id, 'pos_order_id': payment.pos_order_id.id})
            # A refund flagged because its order had not synced yet is compared again now that it has.
            refunds.filtered('review_needed')._review()
        return payments

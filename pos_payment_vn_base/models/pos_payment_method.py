from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    # Provider keys live on vn.payment.account, never on this record: the POS loads this
    # model's fields into every client, and core blocks edits while a session is open.
    vn_payment_account_id = fields.Many2one(
        'vn.payment.account', string='Receiving Account', check_company=True,
        groups='point_of_sale.group_pos_manager')

    def _get_payment_terminal_selection(self):
        return super()._get_payment_terminal_selection() + [('vn_qr', 'Vietnam QR (webhook)')]

    @api.constrains('use_payment_terminal', 'vn_payment_account_id')
    def _check_vn_payment_account(self):
        for method in self.sudo():
            if method.use_payment_terminal == 'vn_qr' and not method.vn_payment_account_id:
                raise ValidationError(_("A Vietnam QR payment method needs a receiving account."))

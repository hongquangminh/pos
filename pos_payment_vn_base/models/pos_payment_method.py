from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    image = fields.Image(max_width=128, max_height=128)

    # Provider keys live on vn.payment.account, never on this record: the POS loads this
    # model's fields into every client, and core blocks edits while a session is open.
    vn_payment_account_id = fields.Many2one(
        'vn.payment.account', string='Receiving Account', check_company=True,
        groups='point_of_sale.group_pos_manager')

    @api.model_create_multi
    def create(self, vals_list):
        # The POS payment screen already shows the standard `image` of a method; only fill it when it is empty.
        Account = self.env['vn.payment.account']
        # A method moves money into its account: only the users of an account restricted to users may put it on a
        # method or take one off it. Record rules do not cover a many2one value, and POS managers can write any
        # method of their company. (Not a constraint: it would only see the new account, not the one a write leaves.)
        Account.browse([vals['vn_payment_account_id'] for vals in vals_list if vals.get('vn_payment_account_id')]) \
            ._vn_check_user()
        vals_list = [
            {**vals, 'image': Account.browse(vals['vn_payment_account_id'])._vn_logo()}
            if vals.get('vn_payment_account_id') and not vals.get('image') else vals
            for vals in vals_list]
        return super().create(vals_list)

    def write(self, vals):
        # The account the method leaves (or loses by being archived), then the one it takes.
        if 'vn_payment_account_id' in vals or 'active' in vals:
            self.sudo().vn_payment_account_id._vn_check_user()
        if 'vn_payment_account_id' in vals:
            self.env['vn.payment.account'].browse(vals['vn_payment_account_id'])._vn_check_user()
        return super().write(vals)

    def unlink(self):
        # Deleting a method (like archiving it) takes the counter's QR payments away from a restricted store.
        self.sudo().vn_payment_account_id._vn_check_user()
        return super().unlink()

    def _is_write_forbidden(self, fields):
        # A logo changes nothing a session depends on (core blocks every other edit while a session is open).
        return super()._is_write_forbidden(fields - {'image'})

    def _vn_apply_logos(self):
        """Give the provider logo to the methods that have none (used when upgrading from a release without logos)."""
        for method in self.with_context(active_test=False).search([('vn_payment_account_id', '!=', False)]):
            if not method.image:
                method.image = method.vn_payment_account_id._vn_logo()

    def _get_payment_terminal_selection(self):
        return super()._get_payment_terminal_selection() + [('vn_qr', 'Vietnam QR (webhook)')]

    @api.constrains('use_payment_terminal', 'vn_payment_account_id', 'company_id')
    def _check_vn_payment_account(self):
        for method in self.sudo():
            account = method.vn_payment_account_id
            if method.use_payment_terminal == 'vn_qr' and not account:
                raise ValidationError(_("A Vietnam QR payment method needs a receiving account."))
            # The POS reads the account with sudo(): without this, a method of one company could take its payments
            # into the bank account of another company.
            if account and account.company_id != method.company_id:
                raise ValidationError(_("The receiving account must belong to the company of the payment method."))

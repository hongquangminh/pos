from odoo import Command, _, api, fields, models


class VnPaymentSetup(models.TransientModel):
    """One screen for a new store: receiving account, payment method and POS wired together. Provider keys stay on
    the account form (each adapter adds its own fields there), so the wizard is the same for every adapter."""
    _name = 'vn.payment.setup'
    _description = 'Vietnam QR Quick Setup'
    # Account, Point of Sale and journal must belong to the company of the wizard (Odoo checks it on create/write).
    _check_company_auto = True

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    account_id = fields.Many2one(
        'vn.payment.account', string="Existing Account", check_company=True,
        help="Leave empty to create a new receiving account. Pick one to add it to another Point of Sale.")
    provider = fields.Selection(
        selection=lambda self: self.env['vn.payment.account']._fields['provider'].selection,
        required=True, compute='_compute_provider', store=True, readonly=False, precompute=True)
    name = fields.Char(
        string="Store Name", required=True, compute='_compute_name', store=True, readonly=False, precompute=True,
        help="Name of the new receiving account and of the new Point of Sale.")
    config_id = fields.Many2one(
        'pos.config', string="Point of Sale", check_company=True,
        help="Leave empty to create a new Point of Sale named after the store. A Point of Sale with an open "
             "session cannot get a new payment method.")
    journal_id = fields.Many2one(
        'account.journal', string="Bank Journal", required=True, check_company=True, domain="[('type', '=', 'bank')]",
        compute='_compute_journal_id', store=True, readonly=False, precompute=True,
        help="Where the QR payments are booked. Ignored when the account already has a payment method.")
    method_name = fields.Char(
        string="Payment Method Name", required=True, compute='_compute_method_name', store=True, readonly=False,
        precompute=True,
        help="What the cashier sees on the payment screen.")

    @api.depends('account_id')
    def _compute_provider(self):
        for setup in self:
            setup.provider = setup.account_id.provider or setup.provider

    @api.depends('account_id', 'config_id')
    def _compute_name(self):
        for setup in self:
            setup.name = setup.account_id.name or setup.config_id.name or setup.name

    @api.depends('company_id')
    def _compute_journal_id(self):
        for setup in self:
            setup.journal_id = self.env['account.journal'].search(
                [('company_id', '=', setup.company_id.id), ('type', '=', 'bank')], limit=1)

    @api.depends('provider')
    def _compute_method_name(self):
        providers = dict(self.env['vn.payment.account']._fields['provider'].selection)
        for setup in self:
            setup.method_name = _("%s QR", providers[setup.provider]) if setup.provider else False

    def action_setup(self):
        self.ensure_one()
        self = self.with_company(self.company_id)
        account = self.account_id or self.env['vn.payment.account'].create(
            {'name': self.name, 'provider': self.provider, 'company_id': self.company_id.id})
        method = self.env['pos.payment.method'].search(
            [('vn_payment_account_id', '=', account.id), ('use_payment_terminal', '=', 'vn_qr')], limit=1)
        if not method:
            # The form fills the outstanding account when a bank journal is picked; create() does not.
            draft = self.env['pos.payment.method'].new(
                {'journal_id': self.journal_id.id, 'company_id': self.company_id.id})
            draft._onchange_journal_id()
            method = self.env['pos.payment.method'].create({
                'name': self.method_name, 'company_id': self.company_id.id, 'journal_id': self.journal_id.id,
                'outstanding_account_id': draft.outstanding_account_id.id,
                'payment_method_type': 'terminal', 'use_payment_terminal': 'vn_qr',
                'vn_payment_account_id': account.id,
            })
        config = self.config_id
        if not config:
            config = self.env['pos.config'].create({'name': self.name, 'company_id': self.company_id.id})
            # A new POS defaults to every non-cash method of the company: drop the QR methods of the other stores.
            config.payment_method_ids = [
                Command.unlink(m.id) for m in config.payment_method_ids if m.use_payment_terminal == 'vn_qr']
        config.payment_method_ids = [Command.link(method.id)]
        # A new account has no keys yet: open it, so the next screen is where they go. Else open the POS.
        record = account if not self.account_id else config
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'type': 'success', 'sticky': False,
                'message': _("%(method)s is set up on %(config)s.", method=method.name, config=config.name),
                'next': {
                    'type': 'ir.actions.act_window', 'res_model': record._name, 'res_id': record.id,
                    'view_mode': 'form', 'views': [(False, 'form')],
                },
            },
        }

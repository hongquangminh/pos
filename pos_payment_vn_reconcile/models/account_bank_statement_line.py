from odoo import fields, models


class AccountBankStatementLine(models.Model):
    _inherit = 'account.bank.statement.line'

    vn_intent_ids = fields.One2many('vn.payment.intent', 'statement_line_id', string="VN QR Payments", readonly=True)

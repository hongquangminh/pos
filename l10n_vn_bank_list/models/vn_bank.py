import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class VnBank(models.Model):
    # Odoo 20 removed `res.bank` (a bank account carries its own bank name and BIC): the list has a model of its own.
    _name = 'vn.bank'
    _description = "Vietnamese Bank"
    _order = 'name'

    name = fields.Char(required=True, index=True)
    bic = fields.Char(
        string="NAPAS BIN", required=True, index=True, help="The 6-digit NAPAS BIN printed in the VietQR payload.")
    active = fields.Boolean(default=True)

    _bic_unique = models.Constraint('unique(bic)', "Each NAPAS BIN can only belong to one bank.")

    @api.constrains('bic')
    def _check_bic(self):
        for bank in self:
            if not re.fullmatch(r'\d{6}', bank.bic or ''):
                raise ValidationError(_("The NAPAS BIN of %(bank)s must be 6 digits.", bank=bank.name))

"""Existing QR payment methods get the logo of their provider (the POS payment screen shows it in place of the
generic card icon). A method that already has an image keeps it."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    api.Environment(cr, SUPERUSER_ID, {})['pos.payment.method']._vn_apply_logos()

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    # The data record is noupdate: rename it only if nobody customised the label.
    env = api.Environment(cr, SUPERUSER_ID, {})
    method = env.ref('payment_vn_sepay.payment_method_vietqr_sepay', raise_if_not_found=False)
    if method and method.name == 'VietQR':
        method.name = 'VietQR (SePay)'

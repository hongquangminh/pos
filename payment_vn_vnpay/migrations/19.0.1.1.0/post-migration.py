"""The payment method record is `noupdate`: turn refunds on for databases installed before 19.0.1.1.0."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    method = env.ref('payment_vn_vnpay.payment_method_vnpay', raise_if_not_found=False)
    if method and method.support_refund == 'none':
        method.support_refund = 'partial'

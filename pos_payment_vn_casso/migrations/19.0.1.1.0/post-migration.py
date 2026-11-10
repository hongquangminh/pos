"""`casso_bank_bin` (a 44-bank Selection) became `casso_bank_id` (res.bank of l10n_vn_bank_list).

Runs after the data of the new dependency is loaded. The old column is still there: Odoo only drops it at the
end of the update.
"""
import logging

from odoo import SUPERUSER_ID, api
from odoo.tools.sql import column_exists

_logger = logging.getLogger(__name__)
TABLE = 'vn_payment_account'


def migrate(cr, version):
    if not column_exists(cr, TABLE, 'casso_bank_bin'):
        return
    cr.execute(f"""
        UPDATE {TABLE} t SET casso_bank_id = (
            SELECT b.id FROM res_bank b JOIN res_country c ON c.id = b.country AND c.code = 'VN'
            WHERE b.bic = t.casso_bank_bin ORDER BY b.id LIMIT 1)
        WHERE t.casso_bank_bin IS NOT NULL AND t.casso_bank_id IS NULL""")
    cr.execute(
        f"SELECT DISTINCT casso_bank_bin FROM {TABLE} WHERE casso_bank_bin IS NOT NULL AND casso_bank_id IS NULL")
    env = api.Environment(cr, SUPERUSER_ID, {})
    for (bin_,) in cr.fetchall():
        # A bank of the list was deleted by hand: recreate it rather than leave the QR without a bank.
        _logger.warning("No Vietnamese res.bank with BIC %s: creating one", bin_)
        bank = env['res.bank'].create({'name': f"Bank {bin_}", 'bic': bin_, 'country': env.ref('base.vn').id})
        cr.execute(f"UPDATE {TABLE} SET casso_bank_id = %s WHERE casso_bank_bin = %s AND casso_bank_id IS NULL",
                   (bank.id, bin_))

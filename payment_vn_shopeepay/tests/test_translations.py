from odoo.tests import TransactionCase, tagged
from odoo.tools import file_open
from odoo.tools.translate import PoFileReader


@tagged('post_install', '-at_install')
class TestTranslations(TransactionCase):

    def test_vi_po_is_importable(self):
        # An entry without `#. module:` or a `#:` reference made `-u` crash on DBs with Vietnamese installed.
        with file_open('payment_vn_shopeepay/i18n/vi.po', 'rb') as po:
            self.assertTrue(list(PoFileReader(po)))

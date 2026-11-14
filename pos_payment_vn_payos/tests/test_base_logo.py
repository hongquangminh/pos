import io
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_open
from odoo.tools.binary import BinaryBytes
from PIL import Image

# Tests of the logo of pos_payment_vn_base. They live here because the base module ships no provider.


@tagged('post_install', '-at_install')
class TestBaseLogo(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({'name': 'Store A', 'provider': 'payos'})
        cls.values = {'name': 'QR', 'payment_provider': 'vn_qr', 'payment_method_type': 'external_qr',
            'type': 'pay_later', 'vn_payment_account_id': cls.account.id}

    def test_a_new_method_gets_the_logo_of_its_provider(self):
        method = self.env['pos.payment.method'].create(self.values)
        self.assertEqual(Image.open(io.BytesIO(method.image.content)).size, (128, 128))  # not shrunk to core's 50x50

    def test_an_image_chosen_by_the_user_is_kept(self):
        with file_open('point_of_sale/static/src/img/card-bank.png', 'rb') as picture:
            own = BinaryBytes(picture.read())
        method = self.env['pos.payment.method'].create({**self.values, 'image': own})
        self.assertNotEqual(method.image, self.account._vn_logo())
        self.assertTrue(method.image)

    def test_a_provider_without_a_logo_leaves_the_image_empty(self):
        target = 'odoo.addons.pos_payment_vn_base.models.vn_payment_account.file_open'
        with patch(target, side_effect=FileNotFoundError):
            self.assertFalse(self.env['pos.payment.method'].create(self.values).image)

    def test_a_method_without_an_image_gets_the_logo_on_upgrade(self):
        method = self.env['pos.payment.method'].create(self.values)
        method.image = False
        method._vn_apply_logos()
        self.assertTrue(method.image)

    def test_the_image_can_change_while_a_session_is_open_but_the_account_cannot(self):
        method = self.env['pos.payment.method'].create(self.values)
        config = self.env['pos.config'].create({'name': 'Store A POS', 'payment_method_ids': [(4, method.id)]})
        config.open_ui()
        method.image = False  # core only blocks the accounting fields while a session is open
        self.assertFalse(method.image)
        with self.assertRaisesRegex(Exception, 'close and validate'):
            method.vn_payment_account_id = self.env['vn.payment.account'].create(
                {'name': 'Store B', 'provider': 'payos'})

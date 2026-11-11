
from odoo.addons.pos_payment_vn_shopeepay import utils
from odoo.tests import BaseCase


class TestShopeepayUtils(BaseCase):

    def test_signature_is_base64_hmac_sha256_of_the_body(self):
        # printf '%s' '{"request_id":"r1","amount":200000}' | openssl dgst -sha256 -hmac secret-key -binary | base64
        self.assertEqual(
            utils.sign('{"request_id":"r1","amount":200000}', 'secret-key'),
            'c6wtnerw8uLEzQtiajO/Z+YtmH+kus9egOW30oPA8j0=')

    def test_signature_depends_on_the_key(self):
        self.assertNotEqual(utils.sign('{}', 'a'), utils.sign('{}', 'b'))

    def test_vnd_amounts_are_sent_in_hundredths(self):
        self.assertEqual(utils.to_units(2000), 200000)
        self.assertEqual(utils.to_units(1999.6), 200000)
        self.assertEqual(utils.from_units(200000), 2000)
        self.assertEqual(utils.from_units(None), 0)

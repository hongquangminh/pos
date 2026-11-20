import base64
import json
import re
from unittest.mock import patch

from odoo.addons.payment_vn_casso import utils
from odoo.addons.payment_vn_casso.controllers.main import CassoController
from odoo.addons.payment_vn_casso.tests.common import SECRET, CassoCommon
from odoo.addons.payment_vn_casso.tests.website_checkout import WebsiteCheckoutMixin
from odoo.tests import tagged

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
PIXEL = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAfbLI3wAAAABJRU5ErkJggg==')


@tagged('post_install', '-at_install')
class CassoCheckoutTest(WebsiteCheckoutMixin, CassoCommon):
    """eCommerce checkout paid by a bank transfer Casso reports; only the Casso API is mocked."""

    def _checkout_to_the_qr_page(self):
        tx, values = self._checkout()
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('pending', 'draft'))  # money is expected
        page = self.url_open(re.search(r'action="([^"]+)"', values['redirect_form_html']).group(1))
        self.assertEqual(page.status_code, 200)
        self.assertIn(tx.provider_reference, page.text)
        return tx

    def _post_webhook(self, payload):
        signature = utils.casso_signature(SECRET, '1731000000000', payload)
        return self.url_open(
            self._build_url(f'{CassoController._webhook_url}/{self.casso.id}'), data=json.dumps(payload),
            headers={'Content-Type': 'application/json', 'X-Casso-Signature': f't=1731000000000,v1={signature}'})

    def test_transfer_reported_by_webhook_confirms_the_order(self):
        tx = self._checkout_to_the_qr_page()
        self.assertEqual(self._post_webhook(self._webhook_payload(code=tx.provider_reference)).status_code, 200)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_transfer_found_by_the_check_button_confirms_the_order(self):
        """No webhook (not configured, or Casso late): the "check now" button of the QR page asks the API."""
        tx = self._checkout_to_the_qr_page()
        url = f'{CassoController._state_url}/{tx.id}/{tx._casso_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page(self._api_transfer(code=tx.provider_reference))):
            self.assertEqual(self.url_open(url).json(), {'state': 'done', 'final': True})
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._checkout_to_the_qr_page()
        self._post_webhook(self._webhook_payload(code=tx.provider_reference, amount=19000))
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))


@tagged('post_install', '-at_install')
class CassoCheckoutTourTest(WebsiteCheckoutMixin, CassoCommon):
    """The same checkout in a browser: the QR page of the module, which polls the shop, and the confirmation page."""

    off_site_gateway = False  # Casso has no page of its own: the customer stays on our QR page
    code = None
    arrived = False  # whether the transfer is in the Casso list

    def setUp(self):
        super().setUp()
        self.enterContext(patch(SEND, side_effect=self._api))
        # The browser loads the QR image; reportlab needs a drawing backend for it, a bare image lacks it.
        self.patch(self.env.registry['ir.actions.report'], 'barcode', lambda *args, **kwargs: PIXEL)

    def _api(self, *args, **kwargs):
        return self._api_page(*([self._api_transfer(code=self.code)] * self.arrived))

    def _at_the_gateway(self, tx):
        self.code = tx.provider_reference

    def _webhook(self, **values):
        payload = self._webhook_payload(code=self.code, **values)
        signature = utils.casso_signature(SECRET, '1731000000000', payload)
        return self._json_call(
            f'{CassoController._webhook_url}/{self.casso.id}', payload,
            {'X-Casso-Signature': f't=1731000000000,v1={signature}'})

    def test_transfer_reported_by_webhook_confirms_the_order(self):
        tx = self._tour_checkout(calls=[self._webhook])
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_transfer_found_by_the_check_button_confirms_the_order(self):
        """No webhook (not configured, or Casso late): the "check now" button of the QR page asks the API."""
        self.arrived = True
        tx = self._tour_checkout(click='#o_casso_check')
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._tour_checkout(calls=[lambda: self._webhook(amount=19000)], outcome='refused')
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

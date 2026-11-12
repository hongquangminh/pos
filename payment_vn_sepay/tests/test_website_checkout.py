import json
import re
from unittest.mock import patch

from odoo.addons.payment_vn_sepay.controllers.main import SepayController
from odoo.addons.payment_vn_sepay.tests.common import API_KEY, SepayCommon
from odoo.addons.payment_vn_sepay.tests.website_checkout import WebsiteCheckoutMixin
from odoo.tests import tagged

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'


@tagged('post_install', '-at_install')
class SepayCheckoutTest(WebsiteCheckoutMixin, SepayCommon):
    """eCommerce checkout paid by a bank transfer SePay reports; only the SePay API is mocked."""

    def _checkout_to_the_qr_page(self):
        tx, values = self._checkout()
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('pending', 'draft'))  # money is expected
        page = self.url_open(re.search(r'action="([^"]+)"', values['redirect_form_html']).group(1))
        self.assertEqual(page.status_code, 200)
        self.assertIn(tx.provider_reference, page.text)
        return tx

    def _post_webhook(self, payload):
        return self.url_open(
            self._build_url(f'{SepayController._webhook_url}/{self.sepay.id}'), data=json.dumps(payload),
            headers={'Content-Type': 'application/json', 'Authorization': f'Apikey {API_KEY}'})

    def test_transfer_reported_by_webhook_confirms_the_order(self):
        tx = self._checkout_to_the_qr_page()
        self.assertEqual(self._post_webhook(self._webhook_payload(code=tx.provider_reference)).status_code, 200)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_transfer_found_by_the_check_button_confirms_the_order(self):
        """No webhook (not configured, or SePay late): the "check now" button of the QR page asks the API."""
        tx = self._checkout_to_the_qr_page()
        url = f'{SepayController._state_url}/{tx.id}/{tx._sepay_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page(self._api_transfer(code=tx.provider_reference))):
            self.assertEqual(self.url_open(url).json(), {'state': 'done', 'final': True})
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._checkout_to_the_qr_page()
        self._post_webhook(self._webhook_payload(code=tx.provider_reference, transferAmount=19000))
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

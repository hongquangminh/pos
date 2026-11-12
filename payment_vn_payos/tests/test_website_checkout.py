from unittest.mock import patch

from odoo.addons.payment_vn_payos.controllers.main import PayosController
from odoo.addons.payment_vn_payos.tests.common import PayosCommon
from odoo.addons.payment_vn_payos.tests.website_checkout import WebsiteCheckoutMixin
from odoo.tests import tagged

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
CHECKOUT_URL = 'https://pay.payos.vn/web/abc'


@tagged('post_install', '-at_install')
class PayosCheckoutTest(WebsiteCheckoutMixin, PayosCommon):
    """eCommerce checkout paid with PayOS; only the PayOS API is mocked."""

    def _checkout_to_payos(self):
        with patch(SEND, return_value={'checkoutUrl': CHECKOUT_URL}):
            tx, values = self._checkout()
        self.assertIn(f'action="{CHECKOUT_URL}"', values['redirect_form_html'])
        self.order_code = int(tx.provider_reference)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('draft', 'draft'))
        return tx

    def test_paid_by_webhook_confirms_the_order(self):
        tx = self._checkout_to_payos()
        response = self._make_json_request(self._build_url(PayosController._webhook_url), self._webhook_payload())
        self.assertEqual(response.status_code, 200)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_paid_and_back_on_the_return_url_confirms_the_order(self):
        """The webhook can be pointed elsewhere (one URL per PayOS channel): the return page asks PayOS."""
        tx = self._checkout_to_payos()
        with patch(SEND, return_value=self._api_data()):
            response = self.url_open(f'{PayosController._return_url}?orderCode={self.order_code}')
        self.assertTrue(response.url.endswith('/payment/status'), response.url)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._checkout_to_payos()
        self._make_json_request(
            self._build_url(PayosController._webhook_url), self._webhook_payload(amount=int(self.amount) - 1000))
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

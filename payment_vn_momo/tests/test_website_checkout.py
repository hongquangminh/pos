from unittest.mock import patch

from odoo.addons.payment_vn_momo.controllers.main import MomoController
from odoo.addons.payment_vn_momo.tests.common import MomoCommon
from odoo.addons.payment_vn_momo.tests.website_checkout import WebsiteCheckoutMixin
from odoo.tests import tagged

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
PAY_PAGE = 'https://test-payment.momo.vn/v2/gateway/pay'
PAY_URL = f'{PAY_PAGE}?t=1'


@tagged('post_install', '-at_install')
class MomoCheckoutTest(WebsiteCheckoutMixin, MomoCommon):
    """eCommerce checkout paid with MoMo; only the MoMo API is mocked, the callbacks are signed requests."""

    def _checkout_to_momo(self):
        with patch(SEND, return_value={'resultCode': 0, 'message': 'Successful.', 'payUrl': PAY_URL}):
            tx, values = self._checkout()
        self.assertIn(f'action="{PAY_PAGE}"', values['redirect_form_html'])
        self.assertIn('name="t"', values['redirect_form_html'])  # the query of the page, as a hidden field
        self.order_id = tx.provider_reference
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('draft', 'draft'))
        return tx

    def test_paid_and_back_on_the_return_url_confirms_the_order(self):
        tx = self._checkout_to_momo()
        params = {k: str(v) for k, v in self._result().items()}
        response = self.url_open(self._build_url(MomoController._return_url), params=params)
        self.assertTrue(response.url.endswith('/payment/status'), response.url)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_ipn_confirms_the_order_when_the_customer_never_comes_back(self):
        tx = self._checkout_to_momo()
        response = self.url_open(self._build_url(MomoController._ipn_url), json=self._result())
        self.assertEqual(response.status_code, 204)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._checkout_to_momo()
        self.url_open(self._build_url(MomoController._ipn_url), json=self._result(amount=1000))
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

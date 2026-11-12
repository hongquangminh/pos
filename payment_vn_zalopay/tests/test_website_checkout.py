import json
from unittest.mock import patch

from odoo.addons.payment_vn_zalopay import const
from odoo.addons.payment_vn_zalopay.controllers.main import ZalopayController
from odoo.addons.payment_vn_zalopay.tests.common import ZalopayCommon
from odoo.addons.payment_vn_zalopay.tests.website_checkout import WebsiteCheckoutMixin
from odoo.tests import tagged

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
ORDER_URL = 'https://qcgateway.zalopay.vn/openinapp?order=abc'


@tagged('post_install', '-at_install')
class ZalopayCheckoutTest(WebsiteCheckoutMixin, ZalopayCommon):
    """eCommerce checkout paid with ZaloPay; only the ZaloPay API is mocked, the callback is a signed request."""

    def _checkout_to_zalopay(self):
        with patch(SEND, return_value={'return_code': 1, 'order_url': ORDER_URL}):
            tx, values = self._checkout()
        self.assertIn('action="https://qcgateway.zalopay.vn/openinapp"', values['redirect_form_html'])
        self.app_trans_id = tx.provider_reference
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('draft', 'draft'))
        return tx

    def _callback(self, body):
        return self.url_open(
            self._build_url(ZalopayController._callback_url), data=json.dumps(body),
            headers={'Content-Type': 'application/json'})

    def test_paid_and_back_on_the_return_url_confirms_the_order(self):
        """ZaloPay's redirect is not trusted for the amount: the return page asks ZaloPay."""
        tx = self._checkout_to_zalopay()
        with patch(SEND, return_value=self._query_answer()):
            response = self.url_open(self._build_url(ZalopayController._return_url), params=self._redirect_params())
        self.assertTrue(response.url.endswith('/payment/status'), response.url)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_callback_confirms_the_order_when_the_customer_never_comes_back(self):
        tx = self._checkout_to_zalopay()
        self.assertEqual(self._callback(self._callback_body()).json(), const.CALLBACK_OK)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._checkout_to_zalopay()
        self._callback(self._callback_body(amount=1000))
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

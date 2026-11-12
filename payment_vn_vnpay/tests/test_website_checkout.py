from odoo.addons.payment_vn_vnpay import const
from odoo.addons.payment_vn_vnpay.controllers.main import VnpayController
from odoo.addons.payment_vn_vnpay.tests.common import VnpayCommon
from odoo.addons.payment_vn_vnpay.tests.website_checkout import WebsiteCheckoutMixin
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class VnpayCheckoutTest(WebsiteCheckoutMixin, VnpayCommon):
    """eCommerce checkout paid with VNPay; the browser and VNPay's server are played by signed requests."""

    def _checkout_to_vnpay(self):
        tx, values = self._checkout()
        self.txn_ref = tx.provider_reference
        self.assertIn('vnp_SecureHash', values['redirect_form_html'])
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('draft', 'draft'))
        return tx

    def test_paid_and_back_on_the_return_url_confirms_the_order(self):
        tx = self._checkout_to_vnpay()
        response = self.url_open(self._build_url(VnpayController._return_url), params=self._return_data())
        self.assertTrue(response.url.endswith('/payment/status'), response.url)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_ipn_confirms_the_order_when_the_customer_never_comes_back(self):
        tx = self._checkout_to_vnpay()
        response = self.url_open(self._build_url(VnpayController._ipn_url), params=self._return_data())
        self.assertEqual(response.json(), const.IPN_OK)
        self._confirm_in_the_browser(tx)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._checkout_to_vnpay()
        response = self.url_open(
            self._build_url(VnpayController._ipn_url), params=self._return_data(vnp_Amount='1000000'))
        self.assertEqual(response.json(), const.IPN_INVALID_AMOUNT)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

from urllib.parse import urlencode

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


@tagged('post_install', '-at_install')
class VnpayCheckoutTourTest(WebsiteCheckoutMixin, VnpayCommon):
    """The same checkout in a browser: the payment form, the redirect, the return page, the confirmation page."""

    def _at_the_gateway(self, tx):
        self.txn_ref = tx.provider_reference

    def _return_url(self):
        return f'{VnpayController._return_url}?{urlencode(self._return_data())}'

    def _ipn(self, **values):
        return self._get_call(VnpayController._ipn_url, self._return_data(**values))

    def test_paid_and_back_on_the_return_url_confirms_the_order(self):
        tx = self._tour_checkout(back=self._return_url)
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_ipn_confirms_the_order_when_the_customer_never_comes_back(self):
        tx = self._tour_checkout(calls=[self._ipn], back='/payment/status')
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('done', 'sale'))

    def test_wrong_amount_never_confirms_the_order(self):
        tx = self._tour_checkout(
            calls=[lambda: self._ipn(vnp_Amount='1000000')], back='/payment/status', outcome='refused')
        self.assertEqual((tx.state, tx.sale_order_ids.state), ('error', 'draft'))

from unittest import SkipTest

from odoo.addons.payment.tests.http_common import PaymentHttpCommon


class WebsiteCheckoutMixin(PaymentHttpCommon):
    """Drive the website_sale checkout over HTTP, like the browser does: add to cart, open the payment
    step, post the transaction route, then follow the provider's redirect and the landing route.

    No browser involved (CI has no Chrome); the provider's gateway is the only thing mocked.
    website_sale is not a dependency of the payment module, so the tests skip when it is absent.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env['ir.module.module'].search_count([('name', '=', 'website_sale'), ('state', '=', 'installed')]):
            raise SkipTest("website_sale is not installed")
        # Without the pricelist feature the cart stays in the company currency.
        cls.env.ref('base.user_root').group_ids = [(4, cls.env.ref('product.group_product_pricelist').id)]
        # What the "Published" switch and the payment method toggle of the provider form do.
        cls.provider.is_published = True
        cls.env['payment.method'].browse(cls.payment_method_id).active = True
        website = cls.env['website'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.pricelist_vnd = cls.env['product.pricelist'].create({
            'name': 'VND', 'currency_id': cls.currency.id, 'website_id': website.id, 'sequence': 0,
            'item_ids': [(0, 0, {'applied_on': '3_global', 'compute_price': 'fixed', 'fixed_price': cls.amount})],
        })
        cls.product_vnd = cls.env['product.product'].create({
            'name': 'Checkout test', 'type': 'service', 'list_price': cls.amount, 'sale_ok': True,
            'website_published': True, 'website_id': False,
        })
        cls.shopper = cls.env['res.users'].create({
            'name': 'Shopper', 'login': 'vn_shopper', 'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
            'partner_id': cls.env['res.partner'].create({
                'name': 'Shopper', 'email': 'shopper@example.com', 'phone': '0900000000',
                'street': '1 Le Loi', 'city': 'Ho Chi Minh', 'zip': '700000',
                'country_id': cls.env.ref('base.vn').id,
            }).id,
        })
        cls.shopper.password = 'vn_shopper'

    def _checkout(self):
        """Cart -> payment step -> transaction. Returns (the transaction, its processing values)."""
        self.authenticate('vn_shopper', 'vn_shopper')
        self.make_jsonrpc_request(self._build_url('/shop/cart/add'), {
            'product_template_id': self.product_vnd.product_tmpl_id.id, 'product_id': self.product_vnd.id,
            'quantity': 1,
        })
        self.assertEqual(self.url_open('/shop/checkout').status_code, 200)  # remembers the order as the last one
        response = self.url_open('/shop/payment')
        self.assertEqual(response.status_code, 200)
        context = self._get_payment_context(response)
        self.assertIn(self.payment_method_id, context['payment_method_ids'])
        processing_values = self.make_jsonrpc_request(self._build_url(context['transaction_route']), {
            'provider_id': self.provider.id, 'payment_method_id': self.payment_method_id, 'token_id': None,
            'flow': 'redirect', 'tokenization_requested': False, 'is_validation': False,
            'landing_route': context['landing_route'], 'access_token': context['access_token'],
            'amount': context['amount'],
        })
        tx = self.env['payment.transaction'].search([('reference', '=', processing_values['reference'])])
        return tx, processing_values

    def _confirm_in_the_browser(self, tx):
        """The status page asks for the processing, the crons confirm the order, the customer lands in the shop."""
        self.make_jsonrpc_request(self._build_url('/payment/process'), {})
        self._run_processing()  # the crons do it by themselves, a minute later
        self._run_post_processing()  # confirms the order
        response = self.url_open(tx.landing_route)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.url.endswith('/shop/confirmation'), response.url)

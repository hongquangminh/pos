from odoo import api, fields, models
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_vn_shopeepay import const, utils
from odoo.addons.payment_vn_shopeepay.controllers.main import ShopeepayController
from odoo.exceptions import ValidationError
from odoo.tools import urls

_logger = get_payment_logger(__name__)


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('shopeepay', 'ShopeePay')], ondelete={'shopeepay': 'set default'})
    shopeepay_client_id = fields.Char(
        string="Client ID", required_if_provider='shopeepay', copy=False, groups='base.group_system')
    shopeepay_secret_key = fields.Char(
        string="Secret Key", required_if_provider='shopeepay', copy=False, groups='base.group_system')
    shopeepay_merchant_ext_id = fields.Char(
        string="Merchant ID", required_if_provider='shopeepay', copy=False, groups='base.group_system')
    shopeepay_store_ext_id = fields.Char(
        string="Store ID", required_if_provider='shopeepay', copy=False, groups='base.group_system')
    shopeepay_api_url = fields.Char(
        string="API URL", copy=False, groups='base.group_system',
        help="Leave empty to use the ShopeePay Checkout address of the provider state (sandbox for Test).")
    shopeepay_webhook_url = fields.Char(string="Callback URL", compute='_compute_shopeepay_webhook_url')

    # === COMPUTE METHODS === #

    @api.depends('code')
    def _compute_shopeepay_webhook_url(self):
        for provider in self:
            provider.shopeepay_webhook_url = (
                urls.urljoin(provider.get_base_url(), ShopeepayController._webhook_url)
                if provider.code == 'shopeepay' else False)

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'shopeepay':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'shopeepay':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {
            **super()._get_removal_values(),
            'shopeepay_client_id': None, 'shopeepay_secret_key': None,
            'shopeepay_merchant_ext_id': None, 'shopeepay_store_ext_id': None, 'shopeepay_api_url': None,
        }

    # === REQUEST HELPERS === #

    def _shopeepay_get_api_url(self):
        self.ensure_one()
        return self.shopeepay_api_url or (
            const.SANDBOX_API_URL if self.state == 'test' else const.PRODUCTION_API_URL)

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != 'shopeepay':
            return super()._build_request_url(endpoint, **kwargs)
        return self._shopeepay_get_api_url().rstrip('/') + endpoint

    def _build_request_headers(self, method, endpoint, payload, **kwargs):
        """Override of `payment`: the signature covers the exact body, so the body is sent as a string
        (`data=`) and signed here; a request without body (GET) is signed on the empty string."""
        if self.code != 'shopeepay':
            return super()._build_request_headers(method, endpoint, payload, **kwargs)
        # shortcut: ShopeePay does not say how a body-less request is signed; the empty string is assumed.
        body = payload if isinstance(payload, str) else ''
        return {
            'Content-Type': 'application/json',
            'X-Airpay-ClientId': self.shopeepay_client_id or '',
            'X-Airpay-Req-H': utils.sign(body, self.shopeepay_secret_key or ''),
        }

    def _parse_response_content(self, response, **kwargs):
        """Override of `payment`: ShopeePay answers business errors with an HTTP error status."""
        if self.code != 'shopeepay':
            return super()._parse_response_content(response, **kwargs)
        try:
            data = response.json()
        except ValueError:
            raise ValidationError(self.env._("ShopeePay answered with an unreadable body."))
        if not isinstance(data, dict):
            raise ValidationError(self.env._("ShopeePay answered with an unreadable body."))
        return data

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'shopeepay':
            return super()._parse_response_error(response)
        body = response.json()
        return body.get('debug_msg') or body.get('error') or body.get('message') or response.text[:200]

from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.addons.payment_vn_zalopay import const
from odoo.exceptions import ValidationError
from odoo.tools import urls


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('zalopay', 'ZaloPay')], ondelete={'zalopay': 'set default'})
    zalopay_app_id = fields.Char(
        string="App ID", required_if_provider='zalopay', copy=False, groups='base.group_system',
        help="The app_id ZaloPay gave you (sandbox and production have different ones).")
    zalopay_key1 = fields.Char(
        string="Key 1", required_if_provider='zalopay', copy=False, groups='base.group_system',
        help="Signs the orders Odoo sends to ZaloPay.")
    zalopay_key2 = fields.Char(
        string="Key 2", required_if_provider='zalopay', copy=False, groups='base.group_system',
        help="Checks the callbacks ZaloPay sends to Odoo.")
    zalopay_api_url = fields.Char(
        string="ZaloPay API URL", copy=False, groups='base.group_system',
        help="Leave empty to use the ZaloPay address of the provider state (sandbox for Test).")

    zalopay_callback_url = fields.Char(string="Callback URL", compute='_compute_zalopay_callback_url')

    # === COMPUTE METHODS === #

    @api.depends('code')
    def _compute_zalopay_callback_url(self):
        for provider in self:
            provider.zalopay_callback_url = (
                urls.urljoin(provider.get_base_url(), '/payment/zalopay/callback')
                if provider.code == 'zalopay' else False)

    def _compute_feature_support_fields(self):
        """Override of `payment` to enable refunds (full and partial) through the ZaloPay refund API."""
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == 'zalopay').update({'support_refund': 'partial'})

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'zalopay':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'zalopay':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {
            **super()._get_removal_values(),
            'zalopay_app_id': None, 'zalopay_key1': None, 'zalopay_key2': None,
        }

    # === REQUEST HELPERS === #

    def _zalopay_get_api_url(self):
        self.ensure_one()
        default = const.SANDBOX_API_URL if self.state == 'test' else const.PRODUCTION_API_URL
        return (self.zalopay_api_url or default).rstrip('/')

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != 'zalopay':
            return super()._build_request_url(endpoint, **kwargs)
        return self._zalopay_get_api_url() + endpoint

    def _build_request_headers(self, *args, **kwargs):
        """Override of `payment`: ZaloPay authenticates with the `mac` in the body."""
        if self.code != 'zalopay':
            return super()._build_request_headers(*args, **kwargs)
        return {}

    def _parse_response_content(self, response, **kwargs):
        """Override of `payment`: ZaloPay answers HTTP 200 with `return_code` 2 on business errors.
        Query Order also answers 2 (failed) and 3 (processing): those are payment states, not errors."""
        if self.code != 'zalopay':
            return super()._parse_response_content(response, **kwargs)
        body = response.json()
        if not isinstance(body, dict):
            raise ValidationError(_("ZaloPay answered something unexpected."))
        return body

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'zalopay':
            return super()._parse_response_error(response)
        return response.text[:200]

    @api.constrains('zalopay_api_url')
    def _check_zalopay_urls_are_https(self):
        """A custom gateway URL must be HTTPS: some answers of the gateway carry no signature, TLS is what
        authenticates them, and the payment page gets the customer's card or wallet."""
        for record in self.sudo():
            for name in ('zalopay_api_url',):
                url = record[name]
                if url and (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname):
                    raise ValidationError(_("%(field)s must be an https:// address.",
                                            field=record._fields[name].string))

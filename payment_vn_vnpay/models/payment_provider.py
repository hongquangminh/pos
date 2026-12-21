from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.addons.payment_vn_vnpay import const
from odoo.exceptions import ValidationError


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('vnpay', 'VNPay')], ondelete={'vnpay': 'set default'})
    vnpay_tmn_code = fields.Char(
        string="Terminal Code", required_if_provider='vnpay', copy=False, groups='base.group_system',
        help="The TmnCode VNPay gave you (the merchant terminal).")
    vnpay_hash_secret = fields.Char(
        string="Hash Secret", required_if_provider='vnpay', copy=False, groups='base.group_system',
        help="The HashSecret VNPay gave you, used to sign and check every message.")
    vnpay_payment_url = fields.Char(
        string="Payment URL", copy=False, groups='base.group_system',
        help="Leave empty to use the VNPay address of the provider state (sandbox for Test).")
    vnpay_api_url = fields.Char(
        string="VNPay API URL", copy=False, groups='base.group_system',
        help="Transaction query address. Leave empty to use the VNPay address of the provider state.")

    vnpay_ipn_url = fields.Char(string="VNPay IPN URL", compute='_compute_vnpay_ipn_url')

    # === COMPUTE METHODS === #

    @api.depends('code')
    def _compute_vnpay_ipn_url(self):
        for provider in self:
            provider.vnpay_ipn_url = (
                provider.get_base_url() + '/payment/vnpay/ipn' if provider.code == 'vnpay' else False)

    def _compute_feature_support_fields(self):
        """Override of `payment` to enable refunds (full and partial) through the VNPay refund API."""
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == 'vnpay').update({'support_refund': 'partial'})

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'vnpay':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'vnpay':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {
            **super()._get_removal_values(),
            'vnpay_tmn_code': None, 'vnpay_hash_secret': None,
        }

    # === REQUEST HELPERS === #

    def _vnpay_get_payment_url(self):
        self.ensure_one()
        sandbox = self.state == 'test'
        return self.vnpay_payment_url or (const.SANDBOX_PAYMENT_URL if sandbox else const.PRODUCTION_PAYMENT_URL)

    def _vnpay_get_api_url(self):
        self.ensure_one()
        sandbox = self.state == 'test'
        return self.vnpay_api_url or (const.SANDBOX_API_URL if sandbox else const.PRODUCTION_API_URL)

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment`: the only VNPay API we call has a fixed address."""
        if self.code != 'vnpay':
            return super()._build_request_url(endpoint, **kwargs)
        return self._vnpay_get_api_url()

    def _build_request_headers(self, *args, **kwargs):
        """Override of `payment`: VNPay authenticates with the signature in the body."""
        if self.code != 'vnpay':
            return super()._build_request_headers(*args, **kwargs)
        return {'Content-Type': 'application/json'}

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'vnpay':
            return super()._parse_response_error(response)
        return response.text[:200]

    @api.constrains('vnpay_payment_url', 'vnpay_api_url')
    def _check_vnpay_urls_are_https(self):
        """A custom gateway URL must be HTTPS: some answers of the gateway carry no signature, TLS is what
        authenticates them, and the payment page gets the customer's card or wallet."""
        for record in self.sudo():
            for name in ('vnpay_payment_url', 'vnpay_api_url'):
                url = record[name]
                if url and (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname):
                    raise ValidationError(_("%(field)s must be an https:// address.",
                                            field=record._fields[name].string))

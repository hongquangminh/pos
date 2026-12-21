from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.addons.payment_vn_momo import const
from odoo.exceptions import ValidationError
from odoo.tools import urls


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('momo', 'MoMo')], ondelete={'momo': 'set default'})
    momo_partner_code = fields.Char(
        string="Partner Code", required_if_provider='momo', copy=False, groups='base.group_system',
        help="The partnerCode MoMo gave you (the merchant account).")
    momo_access_key = fields.Char(
        string="Access Key", required_if_provider='momo', copy=False, groups='base.group_system')
    momo_secret_key = fields.Char(
        string="Secret Key", required_if_provider='momo', copy=False, groups='base.group_system',
        help="Used to sign and check every message.")
    momo_request_type = fields.Selection(
        string="Payment Type",
        selection=[
            ('captureWallet', "MoMo wallet"),
            ('payWithATM', "Domestic ATM card"),
            ('payWithCC', "Credit card"),
        ],
        default='captureWallet', required=True, copy=False, groups='base.group_system',
        help="What the customer pays with on the MoMo page (the `requestType` of the create request). "
             "The MoMo wallet is the tested one; the card types need to be enabled by MoMo for your partner code.")
    momo_api_url = fields.Char(
        string="MoMo API URL", copy=False, groups='base.group_system',
        help="Leave empty to use the MoMo address of the provider state (sandbox for Test).")

    momo_ipn_url = fields.Char(string="MoMo IPN URL", compute='_compute_momo_ipn_url')

    # === COMPUTE METHODS === #

    @api.depends('code')
    def _compute_momo_ipn_url(self):
        for provider in self:
            provider.momo_ipn_url = (
                provider.get_base_url() + '/payment/momo/ipn' if provider.code == 'momo' else False)

    def _compute_feature_support_fields(self):
        """Override of `payment` to enable refunds (full and partial) through the MoMo refund API."""
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == 'momo').update({'support_refund': 'partial'})

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'momo':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'momo':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {
            **super()._get_removal_values(),
            'momo_partner_code': None, 'momo_access_key': None, 'momo_secret_key': None,
        }

    # === REQUEST HELPERS === #

    def _momo_get_api_url(self):
        self.ensure_one()
        return self.momo_api_url or (const.SANDBOX_URL if self.state == 'test' else const.PRODUCTION_URL)

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != 'momo':
            return super()._build_request_url(endpoint, **kwargs)
        return urls.urljoin(self._momo_get_api_url(), endpoint)

    def _build_request_headers(self, *args, **kwargs):
        """Override of `payment`: MoMo authenticates with the signature in the body."""
        if self.code != 'momo':
            return super()._build_request_headers(*args, **kwargs)
        return {'Content-Type': 'application/json'}

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'momo':
            return super()._parse_response_error(response)
        return response.text[:200]

    @api.constrains('momo_api_url')
    def _check_momo_urls_are_https(self):
        """A custom gateway URL must be HTTPS: some answers of the gateway carry no signature, TLS is what
        authenticates them, and the payment page gets the customer's card or wallet."""
        for record in self.sudo():
            for name in ('momo_api_url',):
                url = record[name]
                if url and (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname):
                    raise ValidationError(_("%(field)s must be an https:// address.",
                                            field=record._fields[name].string))

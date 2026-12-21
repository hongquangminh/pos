from odoo import _, fields, models
from odoo.addons.payment_vn_payos import const, utils
from odoo.exceptions import ValidationError
from odoo.tools import urls


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('payos', 'PayOS')], ondelete={'payos': 'set default'})
    payos_client_id = fields.Char(
        string="Client ID", required_if_provider='payos', copy=False, groups='base.group_system')
    payos_api_key = fields.Char(
        string="PayOS API Key", required_if_provider='payos', copy=False, groups='base.group_system')
    payos_checksum_key = fields.Char(
        string="Checksum Key", required_if_provider='payos', copy=False, groups='base.group_system')

    # === COMPUTE METHODS === #

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'payos':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'payos':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {
            **super()._get_removal_values(),
            'payos_client_id': None, 'payos_api_key': None, 'payos_checksum_key': None,
        }

    # === REQUEST HELPERS === #

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != 'payos':
            return super()._build_request_url(endpoint, **kwargs)
        return urls.urljoin(const.PAYOS_URL, endpoint)

    def _build_request_headers(self, *args, **kwargs):
        """Override of `payment` to build the request headers."""
        if self.code != 'payos':
            return super()._build_request_headers(*args, **kwargs)
        return {'x-client-id': self.payos_client_id, 'x-api-key': self.payos_api_key}

    def _parse_response_content(self, response, payos_signed=False, **kwargs):
        """Override of `payment`: PayOS answers HTTP 200 with `code != '00'` on business errors.

        :param bool payos_signed: The answer decides a payment, so its `signature` (made with the checksum key, like
            a webhook's) must match, as PayOS's own SDK requires for payment-requests answers.
        """
        if self.code != 'payos':
            return super()._parse_response_content(response, **kwargs)
        body = response.json()
        if body.get('code') != '00':
            raise ValidationError(_("PayOS refused the request: %s", body.get('desc')))
        if payos_signed and not utils.verify_webhook(body, self.sudo().payos_checksum_key):
            raise ValidationError(_("PayOS answered with an invalid signature."))
        return body.get('data') or {}

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'payos':
            return super()._parse_response_error(response)
        return response.json().get('desc', '')

    # === ACTIONS === #

    def action_payos_register_webhook(self):
        """Send the webhook URL to PayOS; PayOS tests it with a call right away."""
        self.ensure_one()
        webhook_url = urls.urljoin(self.get_base_url(), '/payment/payos/webhook')
        self._send_api_request('POST', '/confirm-webhook', json={'webhookUrl': webhook_url})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'message': _("Webhook registered: %s", webhook_url), 'type': 'success'},
        }

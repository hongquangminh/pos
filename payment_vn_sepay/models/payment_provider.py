import hmac
import re
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.payment_vn_sepay import const, utils
from odoo.exceptions import ValidationError
from odoo.tools import urls


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('sepay', 'SePay')], ondelete={'sepay': 'set default'})
    sepay_bank_id = fields.Many2one(
        'res.bank', string="SePay Bank", copy=False, domain="[('country.code', '=', 'VN'), ('bic', '!=', False)]",
        help="From the Vietnam Bank List app. Its BIC is the NAPAS BIN printed in the QR.")
    sepay_account_number = fields.Char(
        string="SePay Account Number", copy=False,
        help="The number printed in the QR: the bank account, or its virtual account.")
    sepay_code_prefix = fields.Char(
        string="SePay Payment Code Prefix", default='WEB', copy=False,
        help="2 to 5 letters, put before the random code the customer sends as the transfer memo. "
             "If you also use the POS app, give the website a different prefix.")
    sepay_sevqr = fields.Boolean(
        string="Add SEVQR to Memo", default=True,
        help="Puts 'SEVQR' before the payment code in the QR memo. SePay requires it on personal VietinBank "
             "accounts, otherwise the bank never reports the transfer. Harmless on other banks.")
    sepay_webhook_key = fields.Char(
        string="Webhook API Key", copy=False, groups='base.group_system',
        help="Paste it into the SePay webhook (authentication: API Key).")
    sepay_webhook_url = fields.Char(string="SePay Webhook URL", compute='_compute_sepay_webhook_url')
    sepay_environment = fields.Selection(
        [('live', 'Live'), ('test', 'Test Mode (sandbox)')], string="API Environment", default='live',
        help="Which SePay API the API token belongs to. Tokens do not work across environments. "
             "The webhook is configured in SePay and does not depend on this.")
    sepay_api_token = fields.Char(
        string="API Token", copy=False, groups='base.group_system',
        help="Optional. SePay > Company > API Access (in Test Mode for a sandbox token). "
             "Lets Odoo ask SePay for transactions when a webhook is lost.")

    # === COMPUTE METHODS === #

    @api.depends('code')
    def _compute_sepay_webhook_url(self):
        for provider in self:
            provider.sepay_webhook_url = provider.code == 'sepay' and provider.id and urls.urljoin(
                provider.get_base_url(), f'/payment/sepay/webhook/{provider.id}') or False

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'sepay':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CONSTRAINT METHODS === #

    @api.constrains('sepay_code_prefix', 'sepay_account_number', 'sepay_bank_id')
    def _check_sepay_fields(self):
        for provider in self.filtered(lambda p: p.code == 'sepay'):
            if not re.fullmatch('[A-Z]{2,5}', provider.sepay_code_prefix or ''):
                raise ValidationError(_("The payment code prefix must be 2 to 5 upper-case letters (A-Z)."))
            if provider.sepay_bank_id and not re.fullmatch('[0-9]{6}', provider.sepay_bank_id.bic or ''):
                raise ValidationError(_(
                    "The bank must have a 6-digit NAPAS BIN as its BIC (see the Vietnam Bank List app)."))
            if provider.sepay_account_number and not re.fullmatch('[0-9A-Za-z]+', provider.sepay_account_number):
                raise ValidationError(_("The account number must contain only letters and digits."))

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'sepay':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {**super()._get_removal_values(), 'sepay_webhook_key': None, 'sepay_api_token': None}

    # === REQUEST HELPERS === #

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != 'sepay':
            return super()._build_request_url(endpoint, **kwargs)
        return f"{const.SEPAY_API[self.sepay_environment]}{endpoint}"

    def _build_request_headers(self, *args, **kwargs):
        """Override of `payment` to build the request headers."""
        if self.code != 'sepay':
            return super()._build_request_headers(*args, **kwargs)
        return {'Authorization': f"Bearer {self.sepay_api_token}"}

    def _parse_response_content(self, response, **kwargs):
        """Override of `payment`: SePay wraps every answer in `{"status": "success", ...}`."""
        if self.code != 'sepay':
            return super()._parse_response_content(response, **kwargs)
        body = response.json()
        if body.get('status') != 'success':
            raise ValidationError(_("SePay refused the request: %s", body.get('message')))
        return body

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'sepay':
            return super()._parse_response_error(response)
        if response.status_code == 401:
            return _(
                "SePay rejected the API token (HTTP 401). Check that the API Environment (Live or Test Mode) "
                "is the one the token was created in.")
        return response.json().get('message', '')

    # === SEPAY HELPERS === #

    def _sepay_new_code(self):
        """A payment code no other SePay transaction of this provider carries."""
        self.ensure_one()
        Transaction = self.env['payment.transaction'].sudo()
        code = utils.new_code(self.sepay_code_prefix)
        while Transaction.search_count(
                [('provider_id', '=', self.id), ('provider_reference', '=', code)], limit=1):
            code = utils.new_code(self.sepay_code_prefix)
        return code

    def _sepay_match(self, *numbers):
        """Whether one of the account numbers of a SePay transfer is the one configured here."""
        self.ensure_one()
        return bool(self.sepay_account_number) and self.sepay_account_number in numbers

    def _sepay_verify_webhook(self, headers):
        """SePay does not sign the body: the API key it sends back is what authenticates the call."""
        self.ensure_one()
        key = self.sudo().sepay_webhook_key
        return bool(key) and hmac.compare_digest(
            (headers.get('Authorization') or '').encode(), f"Apikey {key}".encode())

    def _sepay_transfers(self, since, pages, reference):
        """Walk the incoming transfers of the configured account since `since`, page by page.

        :return: a generator of (payment codes in the transfer, amount)
        :raise ValidationError: if SePay cannot be reached or refuses.
        """
        self.ensure_one()
        # Times in the SePay API are Vietnam local time. Matching is by code, the date only narrows the list.
        params = {
            'transaction_date_from': utils.to_vn_time(since), 'transfer_type': 'in',
            'transaction_date_sort': 'asc', 'per_page': 100,
        }
        for page in range(1, pages + 1):
            body = self.sudo()._send_api_request(
                'GET', '/transactions', params={**params, 'page': page}, reference=reference)
            for transfer in body['data']:
                if float(transfer['amount_in']) > 0 \
                        and self._sepay_match(transfer.get('va'), transfer.get('account_number')):
                    codes = utils.find_codes(
                        self.sepay_code_prefix, transfer.get('code'), transfer.get('transaction_content'))
                    yield codes, int(float(transfer['amount_in']))
            if not body['meta']['pagination']['has_more']:
                break

    def _sepay_find_transfer(self, tx):
        """Ask SePay for the incoming transfer that carries the code of `tx` (polling fallback).

        :return: the payment data, as `_process` expects it, or None
        :raise ValidationError: if SePay cannot be reached or refuses.
        """
        self.ensure_one()
        if not self.sudo().sepay_api_token:
            return None
        since = fields.Datetime.to_datetime(tx.create_date) - timedelta(minutes=const.QUERY_MARGIN_MINUTES)
        for codes, amount in self._sepay_transfers(since, const.QUERY_PAGES, tx.reference):
            if tx.provider_reference in codes:
                return {'code': tx.provider_reference, 'amount': amount}
        return None

    # === ACTIONS === #

    def action_sepay_generate_key(self):
        self.ensure_one()
        self.sepay_webhook_key = secrets.token_urlsafe(24)

    def action_sepay_check_token(self):
        self.ensure_one()
        self.check_access('write')  # public method: an employee with read access must not call SePay with the token
        body = self.sudo()._send_api_request('GET', '/bank-accounts', params={'per_page': 1})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'message': _("SePay API token works (%s bank accounts).", body['meta']['pagination']['total']),
                'type': 'success',
            },
        }

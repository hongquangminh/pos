import re
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.payment_vn_casso import const, utils
from odoo.exceptions import ValidationError
from odoo.tools import urls


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('casso', 'Casso')], ondelete={'casso': 'set default'})
    casso_bank_id = fields.Many2one(
        'res.bank', string="Casso Bank", copy=False, domain="[('country.code', '=', 'VN'), ('bic', '!=', False)]",
        help="From the Vietnam Bank List app. Its BIC is the NAPAS BIN printed in the QR.")
    casso_account_number = fields.Char(
        string="Casso Account Number", copy=False,
        help="The number printed in the QR: the bank account, or its virtual account.")
    casso_code_prefix = fields.Char(
        string="Casso Payment Code Prefix", default='WEB', copy=False,
        help="2 to 5 letters, put before the random code the customer sends as the transfer memo. "
             "If you also use the POS app, give the website a different prefix.")
    casso_webhook_url = fields.Char(string="Casso Webhook URL", compute='_compute_casso_webhook_url')
    casso_webhook_secret = fields.Char(
        string="Webhook Secret Key", copy=False, groups='base.group_system',
        help="The 'Key bảo mật' that Casso generates for the Webhook V2 integration. "
             "Without it every webhook is rejected.")
    casso_api_key = fields.Char(
        string="Casso API Key", copy=False, groups='base.group_system',
        help="Optional. Casso > Settings > API Keys. "
             "Lets Odoo ask Casso for transactions when a webhook is lost.")

    # === COMPUTE METHODS === #

    @api.depends('code')
    def _compute_casso_webhook_url(self):
        for provider in self:
            provider.casso_webhook_url = provider.code == 'casso' and provider.id and urls.urljoin(
                provider.get_base_url(), f'/payment/casso/webhook/{provider.id}') or False

    def _get_supported_currencies(self):
        """Override of `payment` to return VND only."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'casso':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name == const.SUPPORTED_CURRENCY)
        return supported_currencies

    # === CONSTRAINT METHODS === #

    @api.constrains('casso_code_prefix', 'casso_account_number', 'casso_bank_id')
    def _check_casso_fields(self):
        for provider in self.filtered(lambda p: p.code == 'casso'):
            if not re.fullmatch('[A-Z]{2,5}', provider.casso_code_prefix or ''):
                raise ValidationError(_("The payment code prefix must be 2 to 5 upper-case letters (A-Z)."))
            if provider.casso_bank_id and not re.fullmatch('[0-9]{6}', provider.casso_bank_id.bic or ''):
                raise ValidationError(_(
                    "The bank must have a 6-digit NAPAS BIN as its BIC (see the Vietnam Bank List app)."))
            if provider.casso_account_number and not re.fullmatch('[0-9A-Za-z]+', provider.casso_account_number):
                raise ValidationError(_("The account number must contain only letters and digits."))

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'casso':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _get_removal_values(self):
        """Override of `payment` to wipe the credentials when the module is uninstalled."""
        return {**super()._get_removal_values(), 'casso_webhook_secret': None, 'casso_api_key': None}

    # === REQUEST HELPERS === #

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != 'casso':
            return super()._build_request_url(endpoint, **kwargs)
        return f"{const.CASSO_API}{endpoint}"

    def _build_request_headers(self, *args, **kwargs):
        """Override of `payment` to build the request headers."""
        if self.code != 'casso':
            return super()._build_request_headers(*args, **kwargs)
        return {'Authorization': f"Apikey {self.casso_api_key}"}

    def _parse_response_content(self, response, **kwargs):
        """Override of `payment`: Casso wraps every answer in `{"error": 0, "data": ...}`, also on failures."""
        if self.code != 'casso':
            return super()._parse_response_content(response, **kwargs)
        body = response.json()
        if body.get('error') == 401:
            raise ValidationError(self._casso_unauthorized_message())
        if body.get('error') != 0:
            raise ValidationError(_("Casso refused the request: %s", body.get('message')))
        return body

    def _parse_response_error(self, response):
        """Override of `payment` to parse the error message."""
        if self.code != 'casso':
            return super()._parse_response_error(response)
        if response.status_code == 401:
            return self._casso_unauthorized_message()
        return response.json().get('message', '')

    def _casso_unauthorized_message(self):
        return _("Casso rejected the API key (HTTP 401). Create a new one in Casso > Settings > API Keys.")

    # === CASSO HELPERS === #

    def _casso_new_code(self):
        """A payment code no other Casso transaction of this provider carries."""
        self.ensure_one()
        Transaction = self.env['payment.transaction'].sudo()
        code = utils.new_code(self.casso_code_prefix)
        while Transaction.search_count(
                [('provider_id', '=', self.id), ('provider_reference', '=', code)], limit=1):
            code = utils.new_code(self.casso_code_prefix)
        return code

    def _casso_match(self, *numbers):
        """Whether one of the account numbers of a Casso transaction is the one configured here."""
        self.ensure_one()
        return bool(self.casso_account_number) and self.casso_account_number in numbers

    def _casso_verify_webhook(self, headers, payload):
        """Webhook V2 is signed: `X-Casso-Signature: t=<ms>,v1=<hmac>` with the Key bảo mật. No key, no access."""
        self.ensure_one()
        return utils.verify_casso_signature(
            self.sudo().casso_webhook_secret, headers.get('X-Casso-Signature'), payload)

    def _casso_transfers(self, since, pages, reference):
        """Walk the incoming transfers since `since` (newest first), page by page.

        :return: a generator of (payment codes in the transfer, amount)
        :raise ValidationError: if Casso cannot be reached or refuses.
        """
        self.ensure_one()
        # `fromDate` is a Vietnam local date, so this lists the whole day. Matching is by code, the date only narrows.
        params = {'fromDate': utils.to_vn_date(since), 'sort': 'DESC', 'pageSize': 100}
        for page in range(1, pages + 1):
            data = self.sudo()._send_api_request(
                'GET', '/transactions', params={**params, 'page': page}, reference=reference)['data']
            for transfer in data['records']:
                if (transfer.get('amount') or 0) > 0 \
                        and self._casso_match(transfer.get('bankSubAccId'), transfer.get('virtualAccount')):
                    yield utils.find_codes(self.casso_code_prefix, transfer.get('description')), int(transfer['amount'])
            if not data.get('nextPage'):
                break

    def _casso_find_transfer(self, tx):
        """Ask Casso for the incoming transfer that carries the code of `tx` (polling fallback).

        :return: the payment data, as `_process` expects it, or None
        :raise ValidationError: if Casso cannot be reached or refuses.
        """
        self.ensure_one()
        if not self.sudo().casso_api_key:
            return None
        since = fields.Datetime.to_datetime(tx.create_date) - timedelta(minutes=const.QUERY_MARGIN_MINUTES)
        for codes, amount in self._casso_transfers(since, const.QUERY_PAGES, tx.reference):
            if tx.provider_reference in codes:
                return {'code': tx.provider_reference, 'amount': amount}
        return None

    # === ACTIONS === #

    def action_casso_check_key(self):
        self.ensure_one()
        self.check_access('write')  # public method: an employee with read access must not spend the Casso quota
        accounts = self.sudo()._send_api_request('GET', '/userInfo')['data'].get('bankAccs') or []
        found = any(self._casso_match(account.get('bankSubAccId')) for account in accounts)
        if found:
            message, notification_type = _("Casso API key works and the account %s is linked.",
                                           self.casso_account_number), 'success'
        else:
            message, notification_type = _("Casso API key works (%s bank accounts) but the account %s is not "
                                           "among them.", len(accounts), self.casso_account_number), 'warning'
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'message': message, 'type': notification_type},
        }

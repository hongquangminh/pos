import re
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

import requests
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import utils

CASSO_API = 'https://oauth.casso.vn/v2'
TIMEOUT = 10
VN_TZ = ZoneInfo('Asia/Ho_Chi_Minh')
# The polling fallback lists every transaction since the intent was created and filters locally by code; the cron
# makes that walk once per account (`_vn_walk_once`).
QUERY_MARGIN = timedelta(minutes=5)
QUERY_PAGES = 5  # x 100 transactions


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('casso', 'Casso')], ondelete={'casso': 'cascade'})
    casso_bank_id = fields.Many2one(
        'res.bank', string="Bank", domain="[('country.code', '=', 'VN'), ('bic', '!=', False)]",
        help="From the Vietnam Bank List app. Its BIC is the NAPAS BIN printed in the QR.")
    casso_account_number = fields.Char(
        string="Account Number", help="The number printed in the QR: the bank account, or its virtual account.")
    casso_code_prefix = fields.Char(
        string="Payment Code Prefix", default='POS',
        help="2 to 5 letters put in front of the random code in the transfer memo.")
    casso_webhook_secret = fields.Char(
        string="Webhook Secret Key", groups='base.group_system', copy=False,
        help="The 'Key bảo mật' that Casso generates for the Webhook V2 integration. Without it every webhook "
             "is rejected.")
    casso_api_key = fields.Char(
        string="API Key", groups='base.group_system',
        help="Optional. Casso > Settings > API Keys. Lets Odoo ask Casso for transactions when a webhook is lost.")

    @api.constrains('casso_code_prefix', 'casso_account_number', 'casso_bank_id')
    def _check_casso_fields(self):
        for account in self.filtered(lambda a: a.provider == 'casso'):
            if not re.fullmatch('[A-Z]{2,5}', account.casso_code_prefix or ''):
                raise ValidationError(_("The payment code prefix must be 2 to 5 upper-case letters (A-Z)."))
            if account.casso_bank_id and not re.fullmatch('[0-9]{6}', account.casso_bank_id.bic or ''):
                raise ValidationError(_(
                    "The bank must have a 6-digit NAPAS BIN as its BIC (see the Vietnam Bank List app)."))
            if account.casso_account_number and not re.fullmatch('[0-9A-Za-z]+', account.casso_account_number):
                raise ValidationError(_("The account number must contain only letters and digits."))

    # ---- HTTP -----------------------------------------------------------------

    def _casso_get(self, path, params=None):
        self.ensure_one()
        try:
            response = requests.get(
                f"{CASSO_API}{path}", params=params, timeout=TIMEOUT,
                headers={'Authorization': f"Apikey {self.sudo().casso_api_key}"})
        except requests.RequestException as error:
            raise UserError(_("Casso is not reachable: %s", error)) from error
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code == 401 or body.get('error') == 401:
            raise UserError(_(
                "Casso rejected the API key (HTTP 401). Create a new one in Casso > Settings > API Keys."))
        if response.status_code != 200 or body.get('error') != 0:
            raise UserError(_("Casso refused the request (HTTP %s): %s", response.status_code, body.get('message')))
        return body

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'casso':
            return super()._create_payment(intent)
        if not self.casso_bank_id or not self.casso_account_number:
            raise UserError(_("The Casso receiving account needs a bank and an account number."))
        code = utils.new_code(self.casso_code_prefix)
        while self.env['vn.payment.intent'].sudo().search_count(
                [('account_id', '=', self.id), ('provider_ref', '=', code)], limit=1):
            code = utils.new_code(self.casso_code_prefix)
        intent.write({
            'provider_ref': code,
            'qr_code': utils.build_vietqr(self.casso_bank_id.bic, self.casso_account_number, intent.amount, code),
        })

    def _cancel_payment(self, intent):
        """A static QR cannot be cancelled at Casso. Look for the money first: if it is there the intent turns
        `paid` and the caller's close is a no-op."""
        if self.provider != 'casso':
            return super()._cancel_payment(intent)
        try:
            intent._apply_query()
        except UserError:
            return  # Casso unreachable: let the cashier cancel; late money becomes a mismatch

    def _query_payment(self, intent):
        if self.provider != 'casso':
            return super()._query_payment(intent)
        nothing = {'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False}
        if not self.sudo().casso_api_key:
            return nothing
        since = fields.Datetime.to_datetime(intent.create_date) - QUERY_MARGIN
        for tx in self._vn_walk_once(since, self._casso_walk):
            if (tx.get('amount') or 0) > 0 \
                    and intent.provider_ref in utils.find_codes(self.casso_code_prefix, tx.get('description')) \
                    and self._casso_match(tx.get('bankSubAccId'), tx.get('virtualAccount')):
                # No `txn_id`: the docs do not say the API `id` equals the webhook `id`. The webhook names it later.
                return {'paid': True, 'amount': int(tx['amount']), 'txn_id': None, 'cancelled': False}
        return nothing

    def _casso_walk(self, since):
        """The transactions of the days since `since`, newest first. Returns whether the list was read to its end."""
        # `fromDate` is a Vietnam local date, so this lists the whole day. Matching is by code, the date only narrows.
        params = {
            'fromDate': since.replace(tzinfo=UTC).astimezone(VN_TZ).strftime('%Y-%m-%d'),
            'sort': 'DESC', 'pageSize': 100,
        }
        for page in range(1, QUERY_PAGES + 1):
            data = self._casso_get('/transactions', {**params, 'page': page})['data']
            yield from data['records']
            if not data.get('nextPage'):
                return True
        return False

    def _verify_webhook(self, payload, headers, raw_body):
        if self.provider != 'casso':
            return super()._verify_webhook(payload, headers, raw_body)
        return utils.verify_casso_signature(
            self.sudo().casso_webhook_secret, headers.get('X-Casso-Signature'), payload)

    def _parse_webhook(self, payload):
        if self.provider != 'casso':
            return super()._parse_webhook(payload)
        tx = payload.get('data')
        # Casso also reports outgoing transfers (negative amount) and the "Test call" sample (id 0) to the same URL.
        if payload.get('error') != 0 or not isinstance(tx, dict) or not tx.get('id') \
                or not self._casso_match(tx.get('accountNumber'), tx.get('virtualAccountNumber')):
            return None
        amount = int(round(float(tx.get('amount') or 0)))
        code = self._known_provider_ref(utils.find_codes(self.casso_code_prefix, tx.get('description')))
        if amount <= 0 or not code:
            return None
        return {'provider_ref': code, 'txn_id': str(tx['id']), 'amount': amount}

    def _casso_match(self, *numbers):
        self.ensure_one()
        return self.casso_account_number in numbers

    # ---- UI -------------------------------------------------------------------

    def action_casso_check_key(self):
        self.ensure_one()
        accounts = self._casso_get('/userInfo')['data'].get('bankAccs') or []
        found = any(self._casso_match(acc.get('bankSubAccId')) for acc in accounts)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'message': (_("Casso API key works and the account %s is linked.", self.casso_account_number) if found
                            else _("Casso API key works (%s bank accounts) but the account %s is not among them.",
                                   len(accounts), self.casso_account_number)),
                'type': 'success' if found else 'warning',
            },
        }

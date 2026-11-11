import hmac
import re
import secrets
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

import requests
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import utils

# API v2 is the same on both sides, only the host and the token differ (a Test Mode token only works on the sandbox).
SEPAY_API = {'live': 'https://userapi.sepay.vn/v2', 'test': 'https://userapi-sandbox.sepay.vn/v2'}
TIMEOUT = 10
VN_TZ = ZoneInfo('Asia/Ho_Chi_Minh')
# The polling fallback fetches everything since the intent was created and filters locally by code; the cron
# makes that walk once per account (`_vn_walk_once`).
QUERY_MARGIN = timedelta(minutes=5)
QUERY_PAGES = 5  # x 100 transactions


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('sepay', 'SePay')], ondelete={'sepay': 'cascade'})
    sepay_bank_id = fields.Many2one(
        'res.bank', string="Bank", domain="[('country.code', '=', 'VN'), ('bic', '!=', False)]",
        help="From the Vietnam Bank List app. Its BIC is the NAPAS BIN printed in the QR.")
    sepay_account_number = fields.Char(
        string="Account Number", help="The number printed in the QR: the bank account, or its virtual account.")
    sepay_code_prefix = fields.Char(
        string="Payment Code Prefix", default='POS',
        help="2 to 5 letters. The same prefix must be set in SePay under Company > General Settings > "
             "Payment code structure.")
    sepay_sevqr = fields.Boolean(
        string="Add SEVQR to Memo", default=True,
        help="Puts 'SEVQR' before the payment code in the QR memo. SePay requires it on personal VietinBank "
             "accounts, otherwise the bank never reports the transfer. Harmless on other banks.")
    sepay_webhook_key = fields.Char(
        string="Webhook API Key", groups='base.group_system', copy=False,
        default=lambda self: secrets.token_urlsafe(24),
        help="Paste it into the SePay webhook (authentication: API Key).")
    sepay_environment = fields.Selection(
        [('live', 'Live'), ('test', 'Test Mode (sandbox)')], string="API Environment", default='live', required=True,
        help="Which SePay API the API token belongs to. Tokens do not work across environments. "
             "The webhook is configured in SePay and does not depend on this.")
    sepay_api_token = fields.Char(
        string="API Token", groups='base.group_system',
        help="Optional. SePay > Company > API Access (in Test Mode for a sandbox token). "
             "Lets Odoo ask SePay for transactions when a webhook is lost.")

    @api.constrains('sepay_code_prefix', 'sepay_account_number', 'sepay_bank_id')
    def _check_sepay_fields(self):
        for account in self.filtered(lambda a: a.provider == 'sepay'):
            if not re.fullmatch('[A-Z]{2,5}', account.sepay_code_prefix or ''):
                raise ValidationError(_("The payment code prefix must be 2 to 5 upper-case letters (A-Z)."))
            if account.sepay_bank_id and not re.fullmatch('[0-9]{6}', account.sepay_bank_id.bic or ''):
                raise ValidationError(_(
                    "The bank must have a 6-digit NAPAS BIN as its BIC (see the Vietnam Bank List app)."))
            if account.sepay_account_number and not re.fullmatch('[0-9A-Za-z]+', account.sepay_account_number):
                raise ValidationError(_("The account number must contain only letters and digits."))

    # ---- HTTP -----------------------------------------------------------------

    def _sepay_get(self, path, params=None):
        self.ensure_one()
        try:
            response = requests.get(
                f"{SEPAY_API[self.sepay_environment]}{path}", params=params, timeout=TIMEOUT,
                headers={'Authorization': f"Bearer {self.sudo().sepay_api_token}"})
        except requests.RequestException as error:
            raise UserError(_("SePay is not reachable: %s", error)) from error
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200 or body.get('status') != 'success':
            if response.status_code == 401:
                raise UserError(_(
                    "SePay rejected the API token (HTTP 401). Check that the API Environment (Live or Test Mode) "
                    "is the one the token was created in."))
            raise UserError(_("SePay refused the request (HTTP %s): %s", response.status_code, body.get('message')))
        return body

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'sepay':
            return super()._create_payment(intent)
        if not self.sepay_bank_id or not self.sepay_account_number:
            raise UserError(_("The SePay receiving account needs a bank and an account number."))
        code = utils.new_code(self.sepay_code_prefix)
        while self.env['vn.payment.intent'].sudo().search_count(
                [('account_id', '=', self.id), ('provider_ref', '=', code)], limit=1):
            code = utils.new_code(self.sepay_code_prefix)
        intent.write({
            'provider_ref': code,
            'qr_code': utils.build_vietqr(
                self.sepay_bank_id.bic, self.sepay_account_number, intent.amount,
                f"SEVQR {code}" if self.sepay_sevqr else code),
        })

    def _cancel_payment(self, intent):
        """A static QR cannot be cancelled at SePay. Look for the money first: if it is there the intent turns
        `paid` and the caller's close is a no-op."""
        if self.provider != 'sepay':
            return super()._cancel_payment(intent)
        try:
            intent._apply_query()
        except UserError:
            return  # SePay unreachable: let the cashier cancel; late money becomes a mismatch

    def _query_payment(self, intent):
        if self.provider != 'sepay':
            return super()._query_payment(intent)
        nothing = {'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False}
        if not self.sudo().sepay_api_token:
            return nothing
        since = fields.Datetime.to_datetime(intent.create_date) - QUERY_MARGIN
        for tx in self._vn_walk_once(since, self._sepay_walk):
            codes = utils.find_codes(self.sepay_code_prefix, tx.get('code'), tx.get('transaction_content'))
            if intent.provider_ref in codes and tx['amount_in'] > 0 \
                    and self._sepay_match(tx.get('va'), tx.get('account_number')):
                # No `txn_id`: v2 ids are UUIDs, the webhook's are numbers. The webhook names the payment later.
                return {'paid': True, 'amount': int(tx['amount_in']), 'txn_id': None, 'cancelled': False}
        return nothing

    def _sepay_walk(self, since):
        """The incoming transfers since `since`, oldest first. Returns whether the list was read to its end."""
        # Times in the SePay API are Vietnam local time. Matching is by code, the date only narrows the list.
        params = {
            'transaction_date_from': since.replace(tzinfo=UTC).astimezone(VN_TZ).strftime('%Y-%m-%d %H:%M:%S'),
            'transfer_type': 'in', 'transaction_date_sort': 'asc', 'per_page': 100,
        }
        for page in range(1, QUERY_PAGES + 1):
            body = self._sepay_get('/transactions', {**params, 'page': page})
            yield from body['data']
            if not body['meta']['pagination']['has_more']:
                return True
        return False

    def _verify_webhook(self, payload, headers, raw_body):
        if self.provider != 'sepay':
            return super()._verify_webhook(payload, headers, raw_body)
        key = self.sudo().sepay_webhook_key
        return bool(key) and isinstance(payload, dict) and hmac.compare_digest(
            (headers.get('Authorization') or '').encode(), f"Apikey {key}".encode())

    def _parse_webhook(self, payload):
        if self.provider != 'sepay':
            return super()._parse_webhook(payload)
        # One SePay company can send every bank account and every outgoing transfer to the same URL.
        if payload.get('transferType') != 'in' or not payload.get('id') \
                or not self._sepay_match(payload.get('subAccount'), payload.get('accountNumber')):
            return None
        code = self._known_provider_ref(
            utils.find_codes(self.sepay_code_prefix, payload.get('code'), payload.get('content')))
        if not code:
            return None
        return {
            'provider_ref': code,
            'txn_id': str(payload['id']),
            'amount': int(round(float(payload.get('transferAmount') or 0))),
        }

    def _sepay_match(self, *numbers):
        self.ensure_one()
        return self.sepay_account_number in numbers

    # ---- UI -------------------------------------------------------------------

    def action_sepay_generate_key(self):
        self.ensure_one()
        self.sepay_webhook_key = secrets.token_urlsafe(24)

    def action_sepay_check_token(self):
        self.ensure_one()
        body = self._sepay_get('/bank-accounts', {'per_page': 1})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'message': _("SePay API token works (%s bank accounts).", body['meta']['pagination']['total']),
                'type': 'success',
            },
        }

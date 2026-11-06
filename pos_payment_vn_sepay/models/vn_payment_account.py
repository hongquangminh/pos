import hmac
import re
import secrets
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

import requests
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import utils

SEPAY_API = 'https://my.sepay.vn/userapi'
TIMEOUT = 10
VN_TZ = ZoneInfo('Asia/Ho_Chi_Minh')
# shortcut: the polling fallback fetches everything since the intent was created (one call per pending
# intent, filtered locally by code). Upgrade to one call per account if a store has many pending QRs at once.
QUERY_MARGIN = timedelta(minutes=5)


class VnPaymentAccount(models.Model):
    _inherit = 'vn.payment.account'

    provider = fields.Selection(selection_add=[('sepay', 'SePay')], ondelete={'sepay': 'cascade'})
    sepay_bank_bin = fields.Selection(utils.BANKS, string="Bank")
    sepay_account_number = fields.Char(
        string="Account Number", help="The number printed in the QR: the bank account, or its virtual account.")
    sepay_code_prefix = fields.Char(
        string="Payment Code Prefix", default='POS',
        help="2 to 5 letters. The same prefix must be set in SePay under Company > General Settings > "
             "Payment code structure.")
    sepay_webhook_key = fields.Char(
        string="Webhook API Key", groups='base.group_system', copy=False,
        default=lambda self: secrets.token_urlsafe(24),
        help="Paste it into the SePay webhook (authentication: API Key).")
    sepay_api_token = fields.Char(
        string="API Token", groups='base.group_system',
        help="Optional. SePay > Company > API Access. Lets Odoo ask SePay for transactions when a webhook is lost.")

    @api.constrains('sepay_code_prefix', 'sepay_account_number')
    def _check_sepay_fields(self):
        for account in self.filtered(lambda a: a.provider == 'sepay'):
            if not re.fullmatch('[A-Z]{2,5}', account.sepay_code_prefix or ''):
                raise ValidationError(_("The payment code prefix must be 2 to 5 upper-case letters (A-Z)."))
            if account.sepay_account_number and not re.fullmatch('[0-9A-Za-z]+', account.sepay_account_number):
                raise ValidationError(_("The account number must contain only letters and digits."))

    # ---- HTTP -----------------------------------------------------------------

    def _sepay_get(self, path, params=None):
        self.ensure_one()
        try:
            response = requests.get(
                f"{SEPAY_API}{path}", params=params, timeout=TIMEOUT,
                headers={'Authorization': f"Bearer {self.sudo().sepay_api_token}"})
        except requests.RequestException as error:
            raise UserError(_("SePay is not reachable: %s", error)) from error
        try:
            body = response.json()
        except ValueError:
            body = {}  # a rejected token gets an empty 401 body
        if response.status_code != 200 or body.get('status') != 200:
            if response.status_code in (401, 403):
                raise UserError(_(
                    "SePay rejected the API token (HTTP %s). Use a Live API token: tokens created in "
                    "Test Mode only work with the sandbox API v2.", response.status_code))
            raise UserError(_("SePay refused the request (HTTP %s): %s", response.status_code, body.get('error')))
        return body

    # ---- adapter hooks --------------------------------------------------------

    def _create_payment(self, intent):
        if self.provider != 'sepay':
            return super()._create_payment(intent)
        if not self.sepay_bank_bin or not self.sepay_account_number:
            raise UserError(_("The SePay receiving account needs a bank and an account number."))
        code = utils.new_code(self.sepay_code_prefix)
        while self.env['vn.payment.intent'].sudo().search_count(
                [('account_id', '=', self.id), ('provider_ref', '=', code)], limit=1):
            code = utils.new_code(self.sepay_code_prefix)
        intent.write({
            'provider_ref': code,
            'qr_code': utils.build_vietqr(self.sepay_bank_bin, self.sepay_account_number, intent.amount, code),
        })

    def _cancel_payment(self, intent):
        """A static QR cannot be cancelled at SePay. Only refuse when the money is already there."""
        if self.provider != 'sepay':
            return super()._cancel_payment(intent)
        try:
            result = self._query_payment(intent)
        except UserError:
            return  # SePay unreachable: let the cashier cancel; late money becomes a mismatch
        if result['paid']:
            raise UserError(_("The transfer already arrived."))

    def _query_payment(self, intent):
        if self.provider != 'sepay':
            return super()._query_payment(intent)
        nothing = {'paid': False, 'amount': 0, 'txn_id': None, 'cancelled': False}
        if not self.sudo().sepay_api_token:
            return nothing
        since = fields.Datetime.to_datetime(intent.create_date) - QUERY_MARGIN
        # Times in the SePay API are Vietnam local time. Matching is by code, the date only narrows the list.
        since = since.replace(tzinfo=UTC).astimezone(VN_TZ).strftime('%Y-%m-%d %H:%M:%S')
        body = self._sepay_get('/transactions/list', {'transaction_date_min': since})
        for tx in sorted(body.get('transactions') or [], key=lambda t: int(t['id'])):
            code = utils.find_code(self.sepay_code_prefix, tx.get('code'), tx.get('transaction_content'))
            amount = int(round(float(tx.get('amount_in') or 0)))
            if code == intent.provider_ref and amount > 0 \
                    and self._sepay_match(tx.get('sub_account'), tx.get('account_number')):
                return {'paid': True, 'amount': amount, 'txn_id': str(tx['id']), 'cancelled': False}
        return nothing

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
        code = utils.find_code(self.sepay_code_prefix, payload.get('code'), payload.get('content'))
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
        count = self._sepay_get('/transactions/count').get('count_transactions')
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'message': _("SePay API token works (%s transactions).", count), 'type': 'success'},
        }

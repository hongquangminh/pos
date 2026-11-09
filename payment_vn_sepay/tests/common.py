from odoo.addons.payment.tests.common import PaymentCommon

API_KEY = 'webhook-key'
NUMBER = '0011001234567'


class SepayCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sepay = cls._prepare_provider('sepay', update_values={
            'sepay_bank_id': cls.env.ref('l10n_vn_bank_list.bank_970436').id,
            'sepay_account_number': NUMBER, 'sepay_code_prefix': 'WEB',
            'sepay_webhook_key': API_KEY, 'sepay_api_token': 'token',
        })
        cls.provider = cls.sepay
        cls.payment_method_id = cls.env.ref('payment_vn_sepay.payment_method_vietqr_sepay').id
        cls.payment_method_code = 'vietqr_sepay'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')

    def _create_sepay_tx(self, code='WEBABCD2345', **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = code
        tx._set_pending()
        return tx

    def _webhook_payload(self, code='WEBABCD2345', **values):
        """Shape of a SePay webhook (money in) as seen on staging: `code` empty when the memo has letters."""
        return {
            'id': 92704, 'gateway': 'Vietcombank', 'transactionDate': '2026-11-09 11:08:33',
            'accountNumber': NUMBER, 'subAccount': None, 'code': None, 'content': f'SEVQR {code} chuyen tien',
            'transferType': 'in', 'description': '', 'transferAmount': 20000, 'accumulated': 105000,
            'referenceCode': 'FT26000001', **values,
        }

    def _api_page(self, *transfers, has_more=False):
        """Shape of GET /v2/transactions."""
        return {
            'status': 'success', 'data': list(transfers),
            'meta': {'pagination': {'has_more': has_more, 'total': len(transfers)}},
        }

    def _api_transfer(self, code='WEBABCD2345', **values):
        return {
            'id': 'b3c4-uuid', 'code': None, 'transaction_content': f'SEVQR {code}', 'amount_in': 20000,
            'account_number': NUMBER, 'va': None, **values,
        }

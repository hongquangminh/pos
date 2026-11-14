from odoo.addons.payment.tests.common import PaymentCommon

SECRET = 'casso-secret'
NUMBER = '0011001234567'


class CassoCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Test the real processing: PaymentCommon mocks `_process` and `_post_process` by default.
        cls.enable_process_patcher = cls.enable_post_process_patcher = False
        cls.casso = cls._prepare_provider('casso', update_values={
            'casso_bank_id': cls.env.ref('l10n_vn_bank_list.bank_970436').id,
            'casso_account_number': NUMBER, 'casso_code_prefix': 'WEB',
            'casso_webhook_secret': SECRET, 'casso_api_key': 'key',
        })
        cls.provider = cls.casso
        cls.payment_method_id = cls.env.ref('payment_vn_casso.payment_method_vietqr_casso').id
        cls.payment_method_code = 'vietqr_casso'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')

    def url_open(self, *args, **kwargs):
        # The controllers only record the payment data; the cron processes it a minute later in production.
        response = super().url_open(*args, **kwargs)
        self._run_processing()
        return response

    def _create_transaction(self, *args, **kwargs):
        # Production reaches a transaction through `_get_processing_values` or the processing cron: writes are allowed.
        return super()._create_transaction(*args, **kwargs).with_context(payment_safe_write=True)

    def _create_casso_tx(self, code='WEBABCD2345', **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = code
        tx._set_pending()
        return tx

    def _webhook_payload(self, code='WEBABCD2345', **values):
        """Shape of a Casso Webhook V2 call as seen on staging (VietinBank puts its own code before the memo)."""
        return {'error': 0, 'data': {
            'id': 92704, 'reference': 'FT26000001', 'description': f'ZP7DF8MK3I4I {code} chuyen tien',
            'amount': 20000, 'runningBalance': 105000, 'transactionDateTime': '2026-11-09 11:08:33',
            'accountNumber': NUMBER, 'bankName': 'Vietcombank', 'bankAbbreviation': 'VCB',
            'virtualAccountNumber': '', 'virtualAccountName': '', 'counterAccountName': 'NGUYEN VAN A',
            'counterAccountNumber': '888', 'counterAccountBankId': '970415',
            'counterAccountBankName': 'VietinBank', **values,
        }}

    def _api_page(self, *transfers, next_page=None):
        """Shape of GET /v2/transactions."""
        return {'error': 0, 'message': 'success', 'data': {'records': list(transfers), 'nextPage': next_page}}

    def _api_transfer(self, code='WEBABCD2345', **values):
        return {
            'id': 1, 'description': f'{code} chuyen tien', 'amount': 20000, 'bankSubAccId': NUMBER,
            'virtualAccount': '', **values,
        }

from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_vn_payos import utils

CHECKSUM_KEY = 'checksum-key'


class PayosCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Test the real processing: PaymentCommon mocks `_process` and `_post_process` by default.
        cls.enable_process_patcher = cls.enable_post_process_patcher = False
        cls.payos = cls._prepare_provider('payos', update_values={
            'payos_client_id': 'client-id',
            'payos_api_key': 'api-key',
            'payos_checksum_key': CHECKSUM_KEY,
        })
        cls.provider = cls.payos
        cls.payment_method_id = cls.env.ref('payment_vn_payos.payment_method_vietqr').id
        cls.payment_method_code = 'vietqr'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')
        cls.order_code = 1762574400123456

    def url_open(self, *args, **kwargs):
        # The controllers only record the payment data; the cron processes it a minute later in production.
        response = super().url_open(*args, **kwargs)
        self._run_processing()
        return response

    def _create_transaction(self, *args, **kwargs):
        # Production reaches a transaction through `_get_processing_values` or the processing cron: writes are allowed.
        return super()._create_transaction(*args, **kwargs).with_context(payment_safe_write=True)

    def _create_payos_tx(self, **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = str(self.order_code)
        return tx

    def _api_data(self, status='PAID', **values):
        """Shape of GET /v2/payment-requests/{id}."""
        return {
            'orderCode': self.order_code, 'amount': int(self.amount),
            'amountPaid': int(self.amount) if status == 'PAID' else 0,
            'status': status, **values,
        }

    def _webhook_payload(self, **data_values):
        """Shape of a PayOS webhook, signed like PayOS signs it."""
        data = {
            'orderCode': self.order_code, 'amount': int(self.amount), 'description': 'CS2HTU1YY83 Test',
            'accountNumber': '12345678', 'reference': 'TF230204212323', 'paymentLinkId': 'abc123',
            'code': '00', 'desc': 'success', **data_values,
        }
        return {
            'code': '00', 'desc': 'success', 'success': True, 'data': data,
            'signature': utils.sign_webhook_data(data, CHECKSUM_KEY),
        }

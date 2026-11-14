from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_vn_vnpay import utils

TMN_CODE = 'TESTTMN1'
HASH_SECRET = 'SECRETKEY123'


class VnpayCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Test the real processing: PaymentCommon mocks `_process` and `_post_process` by default.
        cls.enable_process_patcher = cls.enable_post_process_patcher = False
        cls.vnpay = cls._prepare_provider('vnpay', update_values={
            'vnpay_tmn_code': TMN_CODE,
            'vnpay_hash_secret': HASH_SECRET,
        })
        cls.provider = cls.vnpay
        cls.payment_method_id = cls.env.ref('payment_vn_vnpay.payment_method_vnpay').id
        cls.payment_method_code = 'vnpay'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')
        cls.txn_ref = '1762574400123456'

    def url_open(self, *args, **kwargs):
        # The controllers only record the payment data; the cron processes it a minute later in production.
        response = super().url_open(*args, **kwargs)
        self._run_processing()
        return response

    def _create_transaction(self, *args, **kwargs):
        # Production reaches a transaction through `_get_processing_values` or the processing cron: writes are allowed.
        return super()._create_transaction(*args, **kwargs).with_context(payment_safe_write=True)

    def _create_vnpay_tx(self, **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = self.txn_ref
        return tx

    def _return_data(self, response_code='00', status='00', **values):
        """Query string of a return URL / IPN, signed like VNPay signs it."""
        data = {
            'vnp_TmnCode': TMN_CODE, 'vnp_Amount': str(int(self.amount) * 100), 'vnp_BankCode': 'NCB',
            'vnp_BankTranNo': 'VNP14123456', 'vnp_CardType': 'ATM', 'vnp_OrderInfo': 'Thanh toan S1',
            'vnp_PayDate': '20261110120130', 'vnp_ResponseCode': response_code, 'vnp_TransactionNo': '14123456',
            'vnp_TransactionStatus': status, 'vnp_TxnRef': self.txn_ref, **values,
        }
        data['vnp_SecureHash'] = utils.sign(data, HASH_SECRET)
        return data

    def _refund_response(self, status='05', response_code='00', **values):
        """Body of a `refund` answer, signed like VNPay signs it."""
        data = {
            'vnp_ResponseId': 'RESP2', 'vnp_Command': 'refund', 'vnp_ResponseCode': response_code,
            'vnp_Message': 'Refund Success', 'vnp_TmnCode': TMN_CODE, 'vnp_TxnRef': self.txn_ref,
            'vnp_Amount': '500000', 'vnp_BankCode': 'NCB', 'vnp_PayDate': '20261110120130',
            'vnp_TransactionNo': '14123456', 'vnp_TransactionType': '03', 'vnp_TransactionStatus': status,
            'vnp_OrderInfo': 'Hoan tien S1', **values,
        }
        data['vnp_SecureHash'] = utils.sign_refund_response(data, TMN_CODE, HASH_SECRET)
        return data

    def _query_response(self, status='00', response_code='00', **values):
        """Body of a `querydr` answer, signed like VNPay signs it."""
        data = {
            'vnp_ResponseId': 'RESP1', 'vnp_Command': 'querydr', 'vnp_ResponseCode': response_code,
            'vnp_Message': 'Success', 'vnp_TmnCode': TMN_CODE, 'vnp_TxnRef': self.txn_ref,
            'vnp_Amount': str(int(self.amount) * 100), 'vnp_BankCode': 'NCB', 'vnp_PayDate': '20261110120130',
            'vnp_TransactionNo': '14123456', 'vnp_TransactionType': '01', 'vnp_TransactionStatus': status,
            'vnp_OrderInfo': 'Thanh toan S1', **values,
        }
        data['vnp_SecureHash'] = utils.sign_query_response(data, TMN_CODE, HASH_SECRET)
        return data

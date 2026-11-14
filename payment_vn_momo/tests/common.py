from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_vn_momo import utils

PARTNER_CODE = 'MOMOTEST'
ACCESS_KEY = 'ACCESSKEY1'
SECRET_KEY = 'SECRETKEY123'


class MomoCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Test the real processing: PaymentCommon mocks `_process` and `_post_process` by default.
        cls.enable_process_patcher = cls.enable_post_process_patcher = False
        cls.momo = cls._prepare_provider('momo', update_values={
            'momo_partner_code': PARTNER_CODE,
            'momo_access_key': ACCESS_KEY,
            'momo_secret_key': SECRET_KEY,
        })
        cls.provider = cls.momo
        cls.payment_method_id = cls.env.ref('payment_vn_momo.payment_method_momo').id
        cls.payment_method_code = 'momo'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')
        cls.order_id = '1762574400123456'

    def url_open(self, *args, **kwargs):
        # The controllers only record the payment data; the cron processes it a minute later in production.
        response = super().url_open(*args, **kwargs)
        self._run_processing()
        return response

    def _create_transaction(self, *args, **kwargs):
        # Production reaches a transaction through `_get_processing_values` or the processing cron: writes are allowed.
        return super()._create_transaction(*args, **kwargs).with_context(payment_safe_write=True)

    def _create_momo_tx(self, **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = self.order_id
        return tx

    def _result(self, code=0, **values):
        """Body of an IPN (or query string of a return), signed like MoMo signs it."""
        data = {
            'partnerCode': PARTNER_CODE, 'orderId': self.order_id, 'requestId': 'R1', 'amount': int(self.amount),
            'orderInfo': 'Thanh toan S1', 'orderType': 'momo_wallet', 'transId': 4088878653, 'resultCode': code,
            'message': 'Successful.', 'payType': 'qr', 'responseTime': 1762574400000, 'extraData': '', **values,
        }
        data['signature'] = utils.sign_result(data, ACCESS_KEY, SECRET_KEY)
        return data

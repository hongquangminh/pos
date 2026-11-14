import json

from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_vn_zalopay import utils

APP_ID = '2553'
KEY1 = 'key-one'
KEY2 = 'key-two'


class ZalopayCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Test the real processing: PaymentCommon mocks `_process` and `_post_process` by default.
        cls.enable_process_patcher = cls.enable_post_process_patcher = False
        cls.zalopay = cls._prepare_provider('zalopay', update_values={
            'zalopay_app_id': APP_ID, 'zalopay_key1': KEY1, 'zalopay_key2': KEY2,
        })
        cls.provider = cls.zalopay
        cls.payment_method_id = cls.env.ref('payment_vn_zalopay.payment_method_zalopay').id
        cls.payment_method_code = 'zalopay'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')
        cls.app_trans_id = '261110_1762574400123456'

    def url_open(self, *args, **kwargs):
        # The controllers only record the payment data; the cron processes it a minute later in production.
        response = super().url_open(*args, **kwargs)
        self._run_processing()
        return response

    def _create_transaction(self, *args, **kwargs):
        # Production reaches a transaction through `_get_processing_values` or the processing cron: writes are allowed.
        return super()._create_transaction(*args, **kwargs).with_context(payment_safe_write=True)

    def _create_zalopay_tx(self, **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = self.app_trans_id
        return tx

    def _callback_body(self, key2=KEY2, **values):
        """Body of a ZaloPay callback, signed like ZaloPay signs it."""
        data = {
            'app_id': int(APP_ID), 'app_trans_id': self.app_trans_id, 'app_time': 1762574400123,
            'app_user': 'odoo', 'amount': int(self.amount), 'embed_data': '{}', 'item': '[]',
            'zp_trans_id': 261110000012345, 'server_time': 1762574430000, 'channel': 38,
            'merchant_user_id': 'x', 'user_fee_amount': 0, 'discount_amount': 0, **values,
        }
        data = json.dumps(data)
        return {'data': data, 'mac': utils._hmac(data, key2), 'type': 1}

    def _query_answer(self, return_code=1, **values):
        """Shape of the answer of /v2/query."""
        return {
            'return_code': return_code, 'return_message': 'x', 'sub_return_code': 1, 'sub_return_message': 'x',
            'is_processing': return_code == 3, 'amount': int(self.amount) if return_code == 1 else 0,
            'zp_trans_id': 261110000012345 if return_code == 1 else 0, 'server_time': 1762574430000, **values,
        }

    def _redirect_params(self, status='1', key2=KEY2, **values):
        """Query string ZaloPay appends to the redirect URL."""
        params = {
            'appid': APP_ID, 'apptransid': self.app_trans_id, 'pmcid': '38', 'bankcode': '',
            'amount': str(int(self.amount)), 'discountamount': '0', 'status': status, **values,
        }
        params['checksum'] = utils.sign_redirect(params, key2)
        return params

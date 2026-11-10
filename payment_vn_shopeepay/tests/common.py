from odoo.addons.payment.tests.common import PaymentCommon

CLIENT_ID = 'client-id'
SECRET_KEY = 'secret-key'


class ShopeepayCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.shopeepay = cls._prepare_provider('shopeepay', update_values={
            'shopeepay_client_id': CLIENT_ID,
            'shopeepay_secret_key': SECRET_KEY,
            'shopeepay_merchant_ext_id': 'M1',
            'shopeepay_store_ext_id': 'S1',
        })
        cls.provider = cls.shopeepay
        cls.payment_method_id = cls.env.ref('payment_vn_shopeepay.payment_method_shopeepay').id
        cls.payment_method_code = 'shopeepay'
        cls.amount = 20000
        cls.currency = cls._enable_currency('VND')
        cls.checkout_id = 'CHK-0001'

    def _create_shopeepay_tx(self, **values):
        tx = self._create_transaction('redirect', **values)
        tx.provider_reference = self.checkout_id
        return tx

    def _checkout(self, status='Successful', **values):
        """Shape of GET /v1/checkout/:checkout_id."""
        return {
            'checkout_id': self.checkout_id, 'status': status, 'payment_method': 'spp_wallet',
            'created_at': '2026-11-10T12:00:00+07:00', 'updated_at': '2026-11-10T12:01:00+07:00',
            'checkout_details': {}, **values,
        }

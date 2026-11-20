from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.pos_payment_vn_base import vietqr
from odoo.addons.pos_payment_vn_base.tests.common import VnQrTours
from odoo.addons.pos_payment_vn_casso import utils
from odoo.tests import tagged

SECRET = 'casso-secret'
NUMBER = '0011001234567'


@tagged('post_install', '-at_install')
class TestCassoTours(VnQrTours, TestPointOfSaleHttpCommon):
    provider = 'casso'
    TXN_ID = '92704'

    @classmethod
    def _account_values(cls):
        return {
            'casso_bank_id': cls.env.ref('l10n_vn_bank_list.bank_970436').id, 'casso_account_number': NUMBER,
            'casso_webhook_secret': SECRET, 'casso_api_key': 'key',
        }

    def _gateway(self):
        # The payment code is random: a counter makes the first one known to `_webhook()`.
        self.patch(vietqr, 'new_code', lambda prefix: self._issue(f"{prefix}AAAAAAA{'BCDEFGHJKLMN'[len(self.refs)]}"))

        def fake_get(account, path, params=None):
            rows = [{
                'id': int(self.TXN_ID), 'description': f'{ref} chuyen tien', 'bankSubAccId': NUMBER,
                'virtualAccount': '', 'amount': self._paid_amount(ref),
            } for ref in self.refs if self._paid_amount(ref)]
            return {'error': 0, 'data': {'records': rows, 'nextPage': None}}

        self.patch(self.env.registry['vn.payment.account'], '_casso_get', fake_get)

    def _webhook(self):
        body = {'error': 0, 'data': {
            'id': int(self.TXN_ID), 'reference': 'FT26000001', 'description': 'POSAAAAAAAB chuyen tien',
            'amount': 2000, 'accountNumber': NUMBER, 'virtualAccountNumber': '',
        }}
        signature = utils.casso_signature(SECRET, '1731000000000', body)
        return self._json_webhook(
            f'/vn_pay/casso/{self.account.id}/webhook', body, {'X-Casso-Signature': f't=1731000000000,v1={signature}'})

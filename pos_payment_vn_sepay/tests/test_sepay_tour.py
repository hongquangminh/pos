from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.pos_payment_vn_base import vietqr
from odoo.addons.pos_payment_vn_base.tests.common import VnQrTours
from odoo.tests import tagged

KEY = 'webhook-key'
NUMBER = '0011001234567'


@tagged('post_install', '-at_install')
class TestSepayTours(VnQrTours, TestPointOfSaleHttpCommon):
    provider = 'sepay'
    TXN_ID = '92704'

    @classmethod
    def _account_values(cls):
        return {
            'sepay_bank_id': cls.env.ref('l10n_vn_bank_list.bank_970436').id, 'sepay_account_number': NUMBER,
            'sepay_webhook_key': KEY, 'sepay_api_token': 'token',
        }

    def _gateway(self):
        # The payment code is random: a counter makes the first one known to `_webhook()`.
        self.patch(vietqr, 'new_code', lambda prefix: self._issue(f"{prefix}AAAAAAA{'BCDEFGHJKLMN'[len(self.refs)]}"))

        def fake_get(account, path, params=None):
            rows = [{
                'id': f'uuid-{ref}', 'code': None, 'transaction_content': f'SEVQR {ref}', 'va': '',
                'account_number': NUMBER, 'amount_in': self._paid_amount(ref),
            } for ref in self.refs if self._paid_amount(ref)]
            return {'status': 'success', 'data': rows, 'meta': {'pagination': {'has_more': False, 'total': len(rows)}}}

        self.patch(self.env.registry['vn.payment.account'], '_sepay_get', fake_get)

    def _webhook(self):
        body = {
            'id': int(self.TXN_ID), 'gateway': 'Vietcombank', 'transactionDate': '2026-11-06 11:08:33',
            'accountNumber': NUMBER, 'subAccount': '', 'code': None, 'content': 'SEVQR POSAAAAAAAB chuyen tien',
            'transferType': 'in', 'transferAmount': 2000, 'referenceCode': 'FT26000001',
        }
        return self._json_webhook(
            f'/vn_pay/sepay/{self.account.id}/webhook', body, {'Authorization': f'Apikey {KEY}'})

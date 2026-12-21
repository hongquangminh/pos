from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.pos_payment_vn_base.tests.common import VnQrTours
from odoo.addons.pos_payment_vn_momo import utils
from odoo.tests import tagged

from .test_momo_flow import ACCESS_KEY, PARTNER, SECRET


@tagged('post_install', '-at_install')
class TestMomoTours(VnQrTours, TestPointOfSaleHttpCommon):
    provider = 'momo'
    TXN_ID = '4088878653'
    refund_outcome, refund_states = 'done', ['done']
    cancel_finds_payment = False

    @classmethod
    def _account_values(cls):
        return {'momo_partner_code': PARTNER, 'momo_access_key': ACCESS_KEY, 'momo_secret_key': SECRET}

    def _gateway(self):
        # `P` + clock is not predictable: a counter makes the first reference known to `_webhook()`.
        self.patch(self.env.registry['vn.payment.account'], '_vn_new_reference',
                   lambda account: self._issue(f"PTOUR{len(self.refs) + 1}"))

        def fake_api(account, label, method, url, timeout=10, **kwargs):
            body = kwargs['json']
            if url.endswith('/create'):
                return {'resultCode': 0, 'message': 'Successful.', 'payUrl': 'https://test-payment.momo.vn/pay?t=1',
                        'qrCodeUrl': 'momo://app?action=payWithApp&isScanQR=true&sid=1'}
            if url.endswith('/refund'):
                return {'resultCode': 0, 'message': 'Successful.', 'transId': 99}
            paid = self._paid_amount(body['orderId'])  # /query
            if not paid:
                return {'resultCode': 1000, 'message': 'Initiated'}
            return {'resultCode': 0, 'amount': paid, 'transId': int(self.TXN_ID), 'message': 'Successful.',
                    'orderId': body['orderId'], 'partnerCode': body['partnerCode']}

        self.patch(self.env.registry['vn.payment.account'], '_vn_http_json', fake_api)

    def _webhook(self):
        data = {
            'partnerCode': PARTNER, 'orderId': 'PTOUR1', 'requestId': 'R1', 'amount': 2000,
            'orderInfo': 'Thanh toan POS', 'orderType': 'momo_wallet', 'transId': int(self.TXN_ID), 'resultCode': 0,
            'message': 'Successful.', 'payType': 'qr', 'responseTime': 1762574400000, 'extraData': '',
        }
        data['signature'] = utils.sign_result(data, ACCESS_KEY, SECRET)
        return self._json_webhook(f'/vn_pay/momo/{self.account.id}/ipn', data)

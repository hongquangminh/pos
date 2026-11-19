from urllib.parse import urlencode

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.pos_payment_vn_base.tests.common import VnQrTours
from odoo.addons.pos_payment_vn_vnpay import utils
from odoo.tests import tagged

from .test_vnpay_flow import SECRET, TMN_CODE


@tagged('post_install', '-at_install')
class TestVnpayTours(VnQrTours, TestPointOfSaleHttpCommon):
    provider = 'vnpay'
    TXN_ID = '14123456'
    refund_outcome, refund_states = 'done', ['done']
    cancel_finds_payment = False

    @classmethod
    def _account_values(cls):
        return {'vnpay_tmn_code': TMN_CODE, 'vnpay_hash_secret': SECRET}

    def _gateway(self):
        # `P` + clock is not predictable: a counter makes the first reference known to `_webhook()`.
        self.patch(self.env.registry['vn.payment.account'], '_vn_new_reference',
                   lambda account: self._issue(f"PTOUR{len(self.refs) + 1}"))

        def fake_api(account, label, method, url, timeout=10, **kwargs):
            body = kwargs['json']
            ref, paid = body['vnp_TxnRef'], self._paid_amount(body['vnp_TxnRef'])
            if body['vnp_Command'] == 'refund':
                data = {
                    'vnp_ResponseId': 'RESP2', 'vnp_Command': 'refund', 'vnp_ResponseCode': '00',
                    'vnp_Message': 'Refund Success', 'vnp_TmnCode': TMN_CODE, 'vnp_TxnRef': ref,
                    'vnp_Amount': str(body['vnp_Amount']), 'vnp_BankCode': 'NCB', 'vnp_PayDate': '20261110120130',
                    'vnp_TransactionNo': '14123457', 'vnp_TransactionType': body['vnp_TransactionType'],
                    'vnp_TransactionStatus': '05', 'vnp_OrderInfo': 'Hoan tien POS',
                }
                data['vnp_SecureHash'] = utils.sign_refund_response(data, TMN_CODE, SECRET)
                return data
            if not paid:
                return {'vnp_ResponseCode': '91', 'vnp_Message': 'Giao dich khong ton tai'}
            data = {
                'vnp_ResponseId': 'R1', 'vnp_Command': 'querydr', 'vnp_ResponseCode': '00', 'vnp_Message': 'Success',
                'vnp_TmnCode': TMN_CODE, 'vnp_TxnRef': ref, 'vnp_Amount': str(paid * 100), 'vnp_BankCode': 'NCB',
                'vnp_PayDate': '20261110120130', 'vnp_TransactionNo': self.TXN_ID, 'vnp_TransactionType': '01',
                'vnp_TransactionStatus': '00', 'vnp_OrderInfo': 'Query',
            }
            data['vnp_SecureHash'] = utils.sign_query_response(data, TMN_CODE, SECRET)
            return data

        self.patch(self.env.registry['vn.payment.account'], '_vn_http_json', fake_api)

    def _webhook(self):
        data = {
            'vnp_TmnCode': TMN_CODE, 'vnp_Amount': '200000', 'vnp_BankCode': 'NCB', 'vnp_OrderInfo': 'Thanh toan POS',
            'vnp_PayDate': '20261110120130', 'vnp_ResponseCode': '00', 'vnp_TransactionNo': self.TXN_ID,
            'vnp_TransactionStatus': '00', 'vnp_TxnRef': 'PTOUR1',
        }
        data['vnp_SecureHash'] = utils.sign(data, SECRET)
        # The IPN of VNPay is a GET with the signed fields in the query string.
        return {'path': f'/vn_pay/vnpay/ipn?{urlencode(data)}', 'method': 'GET', 'headers': {}, 'body': None}

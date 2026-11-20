from unittest.mock import patch

from odoo.addons.pos_payment_vn_vnpay import utils
from odoo.addons.pos_payment_vn_vnpay.tests.test_vnpay_flow import POST, SECRET, TMN_CODE, FakeResponse
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

BASE_LOGGER = 'odoo.addons.pos_payment_vn_base.models.vn_payment_refund'


@tagged('post_install', '-at_install')
class TestVnpayRefund(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'vnpay', 'vnpay_tmn_code': TMN_CODE, 'vnpay_hash_secret': SECRET,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})

    def _refund(self, amount=2000):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000,
            'provider_ref': 'P1762574400123',
        })
        intent._mark_paid('14123456', 2000)
        return self.env['vn.payment.refund'].create({
            'intent_id': intent.id, 'config_id': self.config.id, 'amount': amount, 'pos_line_uuid': 'r1',
            'pos_order_ref': 'Order 1', 'provider_ref': self.account._refund_new_ref(),
        })

    def _answer(self, response_code='00', status='05', **values):
        data = {
            'vnp_ResponseId': 'RESP2', 'vnp_Command': 'refund', 'vnp_ResponseCode': response_code,
            'vnp_Message': 'Refund Success', 'vnp_TmnCode': TMN_CODE, 'vnp_TxnRef': 'P1762574400123',
            'vnp_Amount': '200000', 'vnp_BankCode': 'NCB', 'vnp_PayDate': '20261110120130',
            'vnp_TransactionNo': '14123457', 'vnp_TransactionType': '02', 'vnp_TransactionStatus': status,
            'vnp_OrderInfo': 'Hoan tien POS Order 1', **values,
        }
        data['vnp_SecureHash'] = utils.sign_refund_response(data, TMN_CODE, SECRET)
        return data

    def test_the_account_can_refund(self):
        self.assertTrue(self.account._refund_supported())

    def test_full_refund_sends_a_signed_type_02_request_and_is_done(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse(self._answer())) as post:
            refund._send()
        body = post.call_args.kwargs['json']
        self.assertEqual((body['vnp_Command'], body['vnp_TransactionType']), ('refund', '02'))
        self.assertEqual((body['vnp_TxnRef'], body['vnp_Amount'], body['vnp_TransactionNo']),
                         ('P1762574400123', 200000, '14123456'))
        self.assertEqual(body['vnp_TransactionDate'], utils.vn_date(refund.intent_id.create_date))
        self.assertEqual(body['vnp_SecureHash'], utils.sign_refund_request(
            body['vnp_RequestId'], body['vnp_Version'], TMN_CODE, '02', body['vnp_TxnRef'], body['vnp_Amount'],
            body['vnp_TransactionNo'], body['vnp_TransactionDate'], body['vnp_CreateBy'], body['vnp_CreateDate'],
            body['vnp_IpAddr'], body['vnp_OrderInfo'], SECRET))
        self.assertEqual((refund.state, refund.provider_txn_id), ('done', '14123457'))

    def test_partial_refund_is_type_03(self):
        refund = self._refund(amount=1000)
        with patch(POST, return_value=FakeResponse(self._answer())) as post:
            refund._send()
        self.assertEqual(post.call_args.kwargs['json']['vnp_TransactionType'], '03')
        self.assertEqual(post.call_args.kwargs['json']['vnp_Amount'], 100000)

    def test_refusal_is_failed_with_the_vnpay_message(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse({'vnp_ResponseCode': '94', 'vnp_Message': 'Duplicate request'})):
            refund._send()
        self.assertEqual(refund.state, 'failed')
        self.assertIn('Duplicate request', refund.message)

    def test_rejected_status_is_failed(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse(self._answer(status='09'))):
            refund._send()
        self.assertEqual(refund.state, 'failed')

    def test_an_unsigned_answer_is_pending_for_a_person(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse({**self._answer(), 'vnp_Amount': '1'})):
            refund._send()
        self.assertEqual(refund.state, 'pending')
        self.assertIn('invalid signature', refund.message)

    @mute_logger(BASE_LOGGER)
    def test_a_lost_answer_never_counts_as_failed(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse(ValueError('html'), text='<html>')):
            refund._send()
        self.assertEqual(refund.state, 'pending')

    @mute_logger(BASE_LOGGER, 'odoo.addons.pos_payment_vn_base.models.vn_payment_account')
    def test_a_server_error_never_counts_as_failed(self):
        # HTTP 5xx with a JSON body: VNPay may have processed the refund, so telling the cashier to transfer by
        # hand could pay the customer twice. Only a refusal (HTTP 200, code other than 00) is `failed`.
        refund = self._refund()
        body = {'vnp_ResponseCode': '99', 'vnp_Message': 'Unknown error'}
        with patch(POST, return_value=FakeResponse(body, status_code=503)):
            refund._send()
        self.assertEqual(refund.state, 'pending')
        self.assertIn('HTTP 503', refund.message)

from unittest.mock import patch

from odoo.addons.pos_payment_vn_zalopay import utils
from odoo.addons.pos_payment_vn_zalopay.tests.test_zalopay_flow import APP_ID, KEY1, KEY2, POST, FakeResponse
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestZalopayRefund(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'zalopay',
            'zalopay_app_id': APP_ID, 'zalopay_key1': KEY1, 'zalopay_key2': KEY2,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})

    def _refund(self, amount=2000, txn_id='261110000012345'):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000,
            'provider_ref': '261110_1762574400123',
        })
        intent._mark_paid(txn_id, 2000)
        return self.env['vn.payment.refund'].create({
            'intent_id': intent.id, 'config_id': self.config.id, 'amount': amount, 'pos_line_uuid': 'r1',
            'pos_order_ref': 'Order 1', 'provider_ref': self.account._refund_new_ref(),
        })

    def _answer(self, return_code=1, **values):
        return FakeResponse({'return_code': return_code, 'return_message': 'x', 'sub_return_code': 1,
                             'sub_return_message': 'x', 'refund_id': 261110000099, **values})

    def test_the_refund_id_has_the_format_zalopay_requires(self):
        self.assertTrue(self.account._refund_supported())
        self.assertRegex(self.account._refund_new_ref(), rf'^\d{{6}}_{APP_ID}_\d+$')

    def test_refund_sends_a_signed_request_and_waits_for_the_query(self):
        refund = self._refund(amount=1500)
        with patch(POST, return_value=self._answer()) as post:
            refund._send()
        self.assertTrue(post.call_args.args[0].endswith('/v2/refund'))
        data = post.call_args.kwargs['data']
        self.assertEqual((data['amount'], data['zp_trans_id'], data['m_refund_id']),
                         (1500, '261110000012345', refund.provider_ref))
        self.assertEqual(data['mac'], utils.sign_refund(
            APP_ID, data['zp_trans_id'], 1500, data['description'], data['timestamp'], KEY1))
        # ZaloPay only says it received the request.
        self.assertEqual((refund.state, refund.provider_txn_id), ('pending', '261110000099'))

    def test_the_trans_id_is_asked_again_when_the_callback_never_gave_it(self):
        refund = self._refund(txn_id=None)
        query = FakeResponse({'return_code': 1, 'amount': 2000, 'zp_trans_id': 261110000012345})
        with patch(POST, side_effect=[query, self._answer()]) as post:
            refund._send()
        self.assertEqual(post.call_args_list[1].kwargs['data']['zp_trans_id'], '261110000012345')

    def test_refusal_is_failed_with_the_zalopay_message(self):
        refund = self._refund()
        with patch(POST, return_value=self._answer(2, sub_return_message='Refund expired')):
            refund._send()
        self.assertEqual(refund.state, 'failed')
        self.assertIn('Refund expired', refund.message)

    def test_query_refund_closes_the_refund(self):
        refund = self._refund()
        for answer, state in (
            (self._answer(3), 'pending'),
            (self._answer(2, sub_return_code=-1), 'pending'),
            (self._answer(2, sub_return_code=-101), 'pending'),
            (self._answer(2, sub_return_code=-14, sub_return_message='bad amount'), 'failed'),
            (self._answer(1), 'done'),
        ):
            with patch(POST, return_value=answer) as post:
                result = self.account._query_refund(refund)
            self.assertTrue(post.call_args.args[0].endswith('/v2/query_refund'))
            data = post.call_args.kwargs['data']
            self.assertEqual(data['mac'], utils.sign_query_refund(
                APP_ID, refund.provider_ref, data['timestamp'], KEY1))
            self.assertEqual(result['state'], state)

    def test_the_cron_closes_a_pending_refund(self):
        refund = self._refund()
        refund.state = 'pending'
        with patch(POST, return_value=self._answer(1)):
            self.env['vn.payment.refund']._cron_poll_refunds()
        self.assertEqual(refund.state, 'done')

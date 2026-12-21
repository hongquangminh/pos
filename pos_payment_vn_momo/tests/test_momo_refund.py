from unittest.mock import patch

from odoo.addons.pos_payment_vn_momo import utils
from odoo.addons.pos_payment_vn_momo.tests.test_momo_flow import ACCESS_KEY, POST, SECRET, FakeResponse
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestMomoRefund(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'momo', 'momo_partner_code': 'MOMOTEST',
            'momo_access_key': ACCESS_KEY, 'momo_secret_key': SECRET,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})

    def _refund(self, amount=2000, txn_id='4088878653'):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000, 'provider_ref': 'P1',
        })
        intent._mark_paid(txn_id, 2000)
        return self.env['vn.payment.refund'].create({
            'intent_id': intent.id, 'config_id': self.config.id, 'amount': amount, 'pos_line_uuid': 'r1',
            'pos_order_ref': 'Order 1', 'provider_ref': self.account._refund_new_ref(),
        })

    def test_the_account_can_refund(self):
        self.assertTrue(self.account._refund_supported())

    def test_refund_sends_a_signed_request_with_the_trans_id_of_the_ipn(self):
        refund = self._refund(amount=1500)
        with patch(POST, return_value=FakeResponse({'resultCode': 0, 'transId': 99, 'message': 'ok'})) as post:
            refund._send()
        self.assertEqual(post.call_args.args[0], 'https://test-payment.momo.vn/v2/gateway/api/refund')
        body = post.call_args.kwargs['json']
        self.assertEqual((body['amount'], body['transId'], body['orderId']), (1500, 4088878653, refund.provider_ref))
        self.assertEqual(body['signature'], utils.sign_refund(body, ACCESS_KEY, SECRET))
        self.assertEqual((refund.state, refund.provider_txn_id), ('done', '99'))

    def test_the_trans_id_is_asked_again_when_the_payment_was_confirmed_without_it(self):
        refund = self._refund(txn_id=None)
        answers = [FakeResponse({'resultCode': 0, 'amount': 2000, 'transId': 4088878653,
                                 'orderId': 'P1', 'partnerCode': 'MOMOTEST'}),
                   FakeResponse({'resultCode': 0})]
        with patch(POST, side_effect=answers) as post:
            refund._send()
        self.assertEqual(post.call_args_list[1].kwargs['json']['transId'], 4088878653)
        self.assertEqual(refund.state, 'done')

    def test_refund_in_progress_stays_pending(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse({'resultCode': 7000, 'message': 'processing'})):
            refund._send()
        self.assertEqual(refund.state, 'pending')

    def test_refusal_is_failed_with_the_momo_message(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse({'resultCode': 1080, 'message': 'Refund not allowed'})):
            refund._send()
        self.assertEqual(refund.state, 'failed')
        self.assertIn('Refund not allowed', refund.message)

    @mute_logger('odoo.addons.pos_payment_vn_base.models.vn_payment_refund')
    def test_a_lost_answer_never_counts_as_failed(self):
        refund = self._refund()
        with patch(POST, return_value=FakeResponse(ValueError('html'), text='<html>')):
            refund._send()
        self.assertEqual(refund.state, 'pending')
        self.assertIn('unknown', refund.message)

from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

REQUEST = 'odoo.addons.pos_payment_vn_shopeepay.models.vn_payment_account.VnPaymentAccount._shopeepay_request'
REF = 'P1762574400123'


def _check(status=3, amount=200000, errcode=0, sn='SN1'):
    transaction = {'reference_id': REF, 'amount': amount, 'transaction_sn': sn, 'status': status}
    return {'errcode': errcode, 'transaction': transaction if errcode == 0 else {}}


@tagged('post_install', '-at_install')
class TestShopeepayPos(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'shopeepay', 'shopeepay_client_id': 'cid',
            'shopeepay_secret_key': 'secret', 'shopeepay_merchant_ext_id': 'M1', 'shopeepay_store_ext_id': 'S1',
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})
        cls.intent = cls.env['vn.payment.intent'].create({
            'account_id': cls.account.id, 'config_id': cls.config.id, 'amount': 2000, 'provider_ref': REF,
        })

    def _notify(self, reference=REF, check=None, account=None):
        account = account or self.account
        with patch(REQUEST, return_value=check or _check()) as request:
            response = self.url_open(
                f'/vn_pay/shopeepay/{account.id}/webhook',
                json={'payment_reference_id': reference, 'payment_status': 1})
        self.intent.invalidate_recordset()
        return response, request

    # --- create / cancel ------------------------------------------------------

    def test_create_asks_for_a_qr_in_hundredths_and_keeps_the_reference(self):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000})
        answer = {'errcode': 0, 'qr_content': '00020101021226', 'qr_url': 'https://x'}
        with patch(REQUEST, return_value=answer) as request:
            self.account._create_payment(intent)
        path, payload = request.call_args.args
        self.assertEqual(path, '/v3/merchant-host/qr/create')
        self.assertEqual((payload['amount'], payload['currency']), (200000, 'VND'))
        self.assertEqual((payload['merchant_ext_id'], payload['store_ext_id']), ('M1', 'S1'))
        self.assertEqual(intent.provider_ref, payload['payment_reference_id'])
        self.assertEqual(intent.qr_code, '00020101021226')

    def test_create_refused_raises(self):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000})
        with patch(REQUEST, return_value={'errcode': 2, 'debug_msg': 'denied'}), self.assertRaises(UserError):
            self.account._create_payment(intent)

    def test_cancel_invalidates_the_qr(self):
        with patch(REQUEST, return_value={'errcode': 0}) as request:
            self.intent._cancel()
        self.assertEqual(request.call_args.args[0], '/v3/merchant-host/qr/invalidate')
        self.assertEqual(request.call_args.args[1]['payment_reference_id'], REF)
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'cancelled')

    def test_cancel_refused_because_the_customer_paid_keeps_it_paid(self):
        def fake(account, path, payload):
            return {'errcode': 1901} if 'invalidate' in path else _check()

        with patch(REQUEST, fake):
            self.intent._cancel()
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'paid')

    # --- status query ---------------------------------------------------------

    def _query(self, **kwargs):
        with patch(REQUEST, return_value=_check(**kwargs)):
            return self.account._query_payment(self.intent)

    def test_query_successful_transaction(self):
        self.assertEqual(self._query(), {'paid': True, 'amount': 2000, 'txn_id': 'SN1', 'cancelled': False})

    def test_query_closed_statuses_cancel_the_intent(self):
        for status in (4, 6, 7):
            self.assertTrue(self._query(status=status)['cancelled'], status)
            self.assertFalse(self._query(status=status)['paid'], status)

    def test_query_in_progress_stays_pending(self):
        for status in (1, 2):
            result = self._query(status=status)
            self.assertEqual((result['paid'], result['cancelled']), (False, False), status)

    def test_query_not_scanned_yet_is_pending(self):
        for errcode in (4, 5):
            result = self._query(errcode=errcode)
            self.assertEqual((result['paid'], result['cancelled']), (False, False), errcode)

    def test_query_error_raises(self):
        with patch(REQUEST, return_value={'errcode': -1, 'debug_msg': 'boom'}), self.assertRaises(UserError):
            self.account._query_payment(self.intent)

    # --- notification ---------------------------------------------------------

    def test_notification_confirms_through_a_status_check_and_is_idempotent(self):
        response, request = self._notify()
        self.assertEqual(response.json()['errcode'], 0)
        self.assertEqual(request.call_args.args[0], '/v3/merchant-host/transaction/check')
        self.assertEqual((self.intent.state, self.intent.provider_txn_id), ('paid', 'SN1'))
        response, request = self._notify()
        self.assertEqual(response.json()['errcode'], 0)
        request.assert_not_called()  # already paid: nothing to ask
        self.assertEqual(self.intent.state, 'paid')

    def test_a_forged_notification_cannot_mark_a_payment_paid(self):
        # The body says "paid", but ShopeePay says the QR was never scanned.
        self._notify(check=_check(errcode=4))
        self.assertEqual(self.intent.state, 'pending')

    def test_notification_with_another_amount_needs_a_person(self):
        self._notify(check=_check(amount=150000))
        self.assertEqual((self.intent.state, self.intent.paid_amount), ('mismatch', 1500))

    def test_failed_status_check_asks_shopeepay_to_resend(self):
        with patch(REQUEST, side_effect=UserError('down')):
            response = self.url_open(
                f'/vn_pay/shopeepay/{self.account.id}/webhook', json={'payment_reference_id': REF})
        self.assertNotEqual(response.json()['errcode'], 0)
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'pending')

    def test_unknown_reference_and_garbage_are_acknowledged_or_rejected(self):
        response, request = self._notify(reference='P1')
        self.assertEqual(response.json()['errcode'], 0)
        request.assert_not_called()
        response = self.url_open(f'/vn_pay/shopeepay/{self.account.id}/webhook', data='not json')
        self.assertEqual(response.status_code, 400)

    def test_notification_cannot_reach_an_intent_of_another_account(self):
        other = self.env['vn.payment.account'].create({'name': 'Other', 'provider': 'shopeepay'})
        response, _request = self._notify(account=other)
        self.assertEqual(response.json()['errcode'], 0)
        self.assertEqual(self.intent.state, 'pending')  # the reference belongs to another account

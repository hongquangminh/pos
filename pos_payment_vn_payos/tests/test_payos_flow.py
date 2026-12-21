import json
from unittest.mock import MagicMock, patch

from odoo.addons.pos_payment_vn_payos import utils
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

KEY = 'checksum-key'


@tagged('post_install', '-at_install')
class TestPayosWebhook(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'payos',
            'payos_client_id': 'id', 'payos_api_key': 'key', 'payos_checksum_key': KEY,
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})
        cls.intent = cls.env['vn.payment.intent'].create({
            'account_id': cls.account.id, 'config_id': cls.config.id,
            'amount': 2000, 'provider_ref': '1001',
        })

    def _post(self, order_code='1001', amount=2000, key=KEY, txn='TXN1'):
        data = {'orderCode': int(order_code), 'amount': amount, 'reference': txn, 'code': '00', 'desc': 'ok'}
        payload = {'code': '00', 'desc': 'success', 'success': True, 'data': data,
                   'signature': utils.sign_webhook_data(data, key)}
        return self.url_open(
            f'/vn_pay/payos/{self.account.id}/webhook',
            data=json.dumps(payload), headers={'Content-Type': 'application/json'})

    def test_paid_and_replay_is_idempotent(self):
        self.assertEqual(self._post().status_code, 200)
        self.intent.invalidate_recordset()
        self.assertEqual((self.intent.state, self.intent.provider_txn_id), ('paid', 'TXN1'))
        self.assertEqual(self._post().status_code, 200)
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'paid')

    def test_bad_signature_is_rejected(self):
        self.assertEqual(self._post(key='wrong').status_code, 401)
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'pending')

    def test_wrong_amount_needs_a_person(self):
        self.assertEqual(self._post(amount=1500).status_code, 200)
        self.intent.invalidate_recordset()
        self.assertEqual((self.intent.state, self.intent.paid_amount), ('mismatch', 1500))

    def test_unknown_reference_still_gets_2xx(self):
        self.assertEqual(self._post(order_code='999').status_code, 200)

    def test_payment_on_cancelled_intent_is_not_lost(self):
        self.intent.state = 'cancelled'
        self._post()
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'mismatch')

    def test_second_transfer_on_same_link_is_recorded_not_dropped(self):
        self._post(txn='TXN1')
        self._post(txn='TXN2')
        self._post(txn='TXN2')  # replay of the extra transfer
        self.intent.invalidate_recordset()
        self.assertEqual((self.intent.state, self.intent.provider_txn_id), ('paid', 'TXN1'))
        extra = self.env['vn.payment.intent'].search([('provider_ref', '=', '1001#TXN2')])
        self.assertEqual((len(extra), extra.state), (1, 'mismatch'))

    def test_webhook_after_query_names_the_transaction(self):
        self.intent._mark_paid(None, 2000)  # found by the query API: no transaction id there
        self._post(txn='TXN1')
        self.intent.invalidate_recordset()
        self.assertEqual((self.intent.state, self.intent.provider_txn_id), ('paid', 'TXN1'))
        self.assertFalse(self.env['vn.payment.intent'].search([('provider_ref', 'like', '#')]))

    def test_second_transfer_after_the_query_found_the_first_is_recorded(self):
        self.intent._mark_paid(None, 1500)  # found by the query API: no transaction id there
        self.intent._mark_paid('TXN9', 500)  # webhook of a second transfer, another amount
        self.intent._mark_paid('TXN9', 500)  # and its replay
        extra = self.env['vn.payment.intent'].search([('provider_txn_id', '=', 'TXN9')])
        self.assertEqual((len(extra), extra.paid_amount), (1, 500))

    def test_webhook_body_that_is_not_an_object_is_refused(self):
        response = self.url_open(
            f'/vn_pay/payos/{self.account.id}/webhook', data='[]', headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 400)

    def test_cancel_cannot_overwrite_paid(self):
        self._post()
        self.assertFalse(self.intent._close('cancelled'))
        self.intent.invalidate_recordset()
        self.assertEqual(self.intent.state, 'paid')

    def _cancel_with(self, status=None, query_fails=False, paid=0):
        """Cancel while PayOS refuses `/cancel` and answers the status query as given."""
        def fake(account, method, path, payload=None, signed=False):
            if path.endswith('/cancel') or query_fails:
                raise UserError('refused')
            return {'status': status, 'amountPaid': paid}

        with patch.object(self.env.registry['vn.payment.account'], '_payos_request', fake):
            self.intent._cancel()
        self.intent.invalidate_recordset()
        return self.intent.state

    def test_cancel_after_the_link_expired_still_closes_the_intent(self):
        self.assertEqual(self._cancel_with('EXPIRED'), 'cancelled')

    def test_cancel_while_payos_is_unreachable_still_closes_the_intent(self):
        self.assertEqual(self._cancel_with(query_fails=True), 'cancelled')

    def test_cancel_refused_because_the_customer_paid_keeps_it_paid(self):
        self.assertEqual(self._cancel_with('PAID', paid=2000), 'paid')

    def _memo_at(self, seconds):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000,
        })
        clock = MagicMock()
        clock.time.return_value = seconds
        with patch('odoo.addons.pos_payment_vn_payos.models.vn_payment_account.time', clock), \
                patch.object(self.env.registry['vn.payment.account'], '_payos_request',
                             return_value={'checkoutUrl': 'u', 'qrCode': 'q'}) as request:
            self.account._create_payment(intent)
        return request.call_args.args[2]['description']

    def test_memo_differs_between_payments_made_seconds_apart(self):
        first, second = self._memo_at(1762000123.5), self._memo_at(1762000124.5)
        self.assertEqual((first, second), ('POS123500', 'POS124500'))  # 9 characters: POS + ms tail

    def test_pos_payload_qr_is_inline_svg(self):
        self.intent.qr_code = '00020101021238570010A000000727'
        self.assertTrue(self.intent._pos_payload(with_qr=True)['qr_image'].startswith('data:image/svg+xml;base64,'))
        self.assertNotIn('qr_image', self.intent._pos_payload())  # the 3 s polls do not redraw it

    def _query_with(self, key=KEY, signature=None):
        """The status query (`Check now`, cron) answered with a paid link signed with `key`."""
        data = {'id': 'link-1', 'orderCode': int(self.intent.provider_ref), 'amount': 2000, 'amountPaid': 2000,
                'amountRemaining': 0, 'status': 'PAID', 'createdAt': '2026-12-21T10:00:00+07:00',
                'transactions': [{'reference': 'TXN1', 'amount': 2000, 'counterAccountName': None}],
                'canceledAt': None, 'cancellationReason': None}
        response = MagicMock(status_code=200)
        response.json.return_value = {
            'code': '00', 'desc': 'success', 'data': data,
            'signature': utils.sign_webhook_data(data, key) if signature is None else signature}
        with patch('requests.get', return_value=response):
            self.intent._apply_query()
        self.intent.invalidate_recordset()
        return self.intent.state

    def test_query_answer_signed_with_the_checksum_key_is_believed(self):
        self.assertEqual(self._query_with(), 'paid')

    def test_query_answer_without_a_valid_signature_is_refused(self):
        for key, signature in (('wrong', None), (KEY, '')):  # another key, no signature
            with self.subTest(key=key, signature=signature), \
                    self.assertRaisesRegex(UserError, 'invalid signature'):
                self._query_with(key, signature)
            self.assertEqual(self.intent.state, 'pending')

    def test_check_connection_creates_and_cancels_a_test_link(self):
        def answer(**kw):
            response = MagicMock(status_code=200)
            response.json.return_value = {'code': '00', 'desc': 'success', 'data': {}, **kw}
            return response
        with patch('requests.post', return_value=answer()) as post:
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['ok'])
        (create, cancel) = post.call_args_list
        payload = create.kwargs['json']
        self.assertEqual(payload['amount'], 2000)
        self.assertEqual(
            payload['signature'],
            utils.sign_payment_request(2000, payload['cancelUrl'], payload['description'], payload['orderCode'],
                                       payload['returnUrl'], KEY))
        self.assertTrue(cancel.args[0].endswith(f"/v2/payment-requests/{payload['orderCode']}/cancel"))
        # A link that cannot be cancelled is not a failed check: it expires by itself.
        with patch('requests.post', side_effect=[answer(), answer(code='214', desc='no')]):
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['ok'])
        with patch('requests.post', return_value=answer(code='214', desc='Gateway not found')), \
                self.assertRaisesRegex(UserError, 'Gateway not found'):
            self.account._vn_check_credentials()

import json
from datetime import timedelta
from unittest.mock import patch

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_casso import utils
from odoo.addons.payment_vn_casso.controllers.main import CassoController
from odoo.addons.payment_vn_casso.tests.common import NUMBER, SECRET, CassoCommon
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Datetime
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'


@tagged('post_install', '-at_install')
class CassoTest(CassoCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.casso._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._get_compatible_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.casso in providers, expected, currency.name)

    def test_bank_must_have_a_napas_bin(self):
        swift = self.env['res.bank'].create(
            {'name': 'Foreign', 'bic': 'VCBVVNVX', 'country': self.env.ref('base.vn').id})
        with self.assertRaises(ValidationError):
            self.casso.casso_bank_id = swift

    def test_code_prefix_and_account_number_are_checked(self):
        with self.assertRaises(ValidationError):
            self.casso.casso_code_prefix = 'web'
        with self.assertRaises(ValidationError):
            self.casso.casso_account_number = '0011 001'

    def test_webhook_url_names_the_provider(self):
        provider = self.env.ref('payment_vn_casso.payment_provider_casso')
        self.assertTrue(provider.casso_webhook_url.endswith(f'/payment/casso/webhook/{provider.id}'))

    # --- rendering ------------------------------------------------------------

    def test_rendering_gives_a_code_goes_pending_and_points_to_the_page(self):
        tx = self._create_transaction('redirect')
        values = tx._get_specific_rendering_values({})
        self.assertRegex(tx.provider_reference, r'^WEB[A-HJ-NP-Z2-9]{8}$')
        self.assertEqual(tx.state, 'pending')
        self.assertEqual(values, {'api_url': f'/payment/casso/pay/{tx.id}/{tx._casso_access_token()}'})

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_missing_bank_details_set_the_transaction_in_error(self):
        self.casso.casso_account_number = False
        tx = self._create_transaction('redirect')
        self.assertEqual(tx._get_specific_rendering_values({}), {})
        self.assertEqual(tx.state, 'error')

    def test_qr_carries_amount_account_and_memo(self):
        tx = self._create_casso_tx()
        qr = tx._casso_get_qr_payload()
        self.assertEqual(qr[-4:], utils.crc16_ccitt(qr[:-4]))
        self.assertIn('540520000', qr)
        self.assertIn(NUMBER, qr)
        self.assertIn('WEBABCD2345', qr)

    # --- the QR page ----------------------------------------------------------

    def test_page_shows_the_payment_details(self):
        tx = self._create_casso_tx()
        response = self.url_open(tx._casso_get_page_url())
        self.assertEqual(response.status_code, 200)
        for text in ('WEBABCD2345', NUMBER, self.casso.casso_bank_id.name, '/report/barcode/'):
            self.assertIn(text, response.text)

    def test_page_refuses_a_wrong_token(self):
        tx = self._create_casso_tx()
        self.assertEqual(self.url_open(f'/payment/casso/pay/{tx.id}/wrong').status_code, 404)
        self.assertEqual(self.url_open(f'/payment/casso/state/{tx.id}/wrong').status_code, 404)

    def test_page_of_a_paid_transaction_goes_to_the_status_page(self):
        tx = self._create_casso_tx()
        tx._set_done()
        response = self.url_open(tx._casso_get_page_url())
        self.assertTrue(response.url.endswith('/payment/status'))

    def test_state_route_reports_the_state(self):
        tx = self._create_casso_tx()
        url = f'{CassoController._state_url}/{tx.id}/{tx._casso_access_token()}'
        self.assertEqual(self.url_open(url).json(), {'state': 'pending', 'final': False})
        tx._set_done()
        self.assertEqual(self.url_open(url).json(), {'state': 'done', 'final': True})

    def test_state_route_with_check_asks_casso(self):
        tx = self._create_casso_tx()
        url = f'{CassoController._state_url}/{tx.id}/{tx._casso_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page(self._api_transfer())):
            self.assertEqual(self.url_open(url).json(), {'state': 'done', 'final': True})

    def test_state_route_asks_casso_at_most_once_per_interval(self):
        tx = self._create_casso_tx()
        url = f'{CassoController._state_url}/{tx.id}/{tx._casso_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page()) as send:
            self.url_open(url)
            self.url_open(url)
            self.assertEqual(send.call_count, 1)
            tx.casso_last_check -= timedelta(seconds=31)
            self.url_open(url)
            self.assertEqual(send.call_count, 2)

    @mute_logger('odoo.addons.payment_vn_casso.controllers.main')
    def test_state_route_survives_casso_being_down(self):
        tx = self._create_casso_tx()
        url = f'{CassoController._state_url}/{tx.id}/{tx._casso_access_token()}?check=1'
        with patch(SEND, side_effect=ValidationError("down")):
            self.assertEqual(self.url_open(url).json(), {'state': 'pending', 'final': False})

    # --- webhook --------------------------------------------------------------

    def _post_webhook(self, payload=None, secret=SECRET, provider=None, header=None):
        payload = payload or self._webhook_payload()
        headers = {'Content-Type': 'application/json'}
        if header or secret:
            signature = utils.casso_signature(secret, '1731000000000', payload)
            headers['X-Casso-Signature'] = header or f"t=1731000000000,v1={signature}"
        url = f'{CassoController._webhook_url}/{(provider or self.casso).id}'
        return self.url_open(self._build_url(url), data=json.dumps(payload), headers=headers)

    def test_webhook_confirms_the_transaction(self):
        tx = self._create_casso_tx()
        response = self._post_webhook()
        self.assertEqual((response.status_code, response.json()), (200, {'success': True}))
        self.assertEqual(tx.state, 'done')

    def test_webhook_finds_the_code_after_a_bank_tag_that_looks_like_the_prefix(self):
        self.casso.casso_code_prefix = 'MB'
        tx = self._create_casso_tx(code='MBK7Q2M9XW')
        self._post_webhook(self._webhook_payload(description='MBVCB.7712345678.MBK7Q2M9XW chuyen tien'))
        self.assertEqual(tx.state, 'done')

    @mute_logger('odoo.addons.payment_vn_casso.controllers.main')
    def test_webhook_with_a_bad_signature_is_refused(self):
        tx = self._create_casso_tx()
        payload = self._webhook_payload()
        good = utils.casso_signature(SECRET, '1731000000000', payload)
        for secret, header in (
            (None, None), ('other', None), (SECRET, f't=1731000000000,v1={good[:-1]}0'),
            (SECRET, 'garbage'), (SECRET, f'v1={good}'),
        ):
            self.assertEqual(
                self._post_webhook(payload, secret=secret, header=header).status_code, 403, (secret, header))
        self.assertEqual(tx.state, 'pending')

    @mute_logger('odoo.addons.payment_vn_casso.controllers.main')
    def test_webhook_without_a_secret_configured_refuses_everything(self):
        tx = self._create_casso_tx()
        self.casso.casso_webhook_secret = False
        self.assertEqual(self._post_webhook().status_code, 403)
        self.assertEqual(tx.state, 'pending')

    def test_webhook_with_a_body_that_is_not_json_is_a_bad_request(self):
        url = self._build_url(f'{CassoController._webhook_url}/{self.casso.id}')
        self.assertEqual(self.url_open(url, data='not json').status_code, 400)

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_webhook_short_payment_is_an_error(self):
        tx = self._create_casso_tx()
        self._post_webhook(self._webhook_payload(amount=2000))
        self._post_webhook(self._webhook_payload(amount=2000))
        self.assertEqual(tx.state, 'error')

    @mute_logger('odoo.addons.payment_vn_casso.models.payment_transaction')
    def test_webhook_for_something_else_is_acknowledged_and_ignored(self):
        tx = self._create_casso_tx()
        for values in (
            {'amount': -20000}, {'amount': 0}, {'accountNumber': '999'}, {'description': 'no code'},
            {'description': 'WEBZZZZ2222'}, {'id': 0},  # `id` 0 is the "Gọi thử" sample
        ):
            self.assertEqual(self._post_webhook(self._webhook_payload(**values)).status_code, 200, values)
        self.assertEqual(self._post_webhook({'error': 1, 'data': None}).status_code, 200)
        self.assertEqual(tx.state, 'pending')

    def test_webhook_matches_the_virtual_account(self):
        tx = self._create_casso_tx()
        self._post_webhook(self._webhook_payload(accountNumber='0000', virtualAccountNumber=NUMBER))
        self.assertEqual(tx.state, 'done')

    def test_webhook_does_not_cross_providers(self):
        other = self.casso.copy({'name': 'Other Casso', 'casso_webhook_secret': 'other-secret'})
        tx = self._create_casso_tx()
        self._post_webhook(secret='other-secret', provider=other)
        self.assertEqual(tx.state, 'pending')

    def test_webhook_replay_changes_nothing(self):
        tx = self._create_casso_tx()
        self._post_webhook()
        with patch.object(type(tx), '_log_message_on_linked_documents', autospec=True) as log:
            self._post_webhook()
        self.assertEqual(tx.state, 'done')
        self.assertEqual(tx.casso_txn_id, '92704')
        log.assert_not_called()

    def test_a_second_transfer_with_the_same_code_leaves_a_note_on_the_order(self):
        tx = self._create_casso_tx()
        self._post_webhook()
        with patch.object(type(tx), '_log_message_on_linked_documents', autospec=True) as log:
            self._post_webhook(self._webhook_payload(id=92705))
        self.assertEqual(tx.state, 'done')
        log.assert_called_once()
        self.assertIn('paid twice', log.call_args.args[1])
        self.assertIn('92705', log.call_args.args[1])

    def test_the_webhook_of_a_transfer_found_by_polling_only_names_it(self):
        tx = self._create_casso_tx()
        url = f'{CassoController._state_url}/{tx.id}/{tx._casso_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page(self._api_transfer())):
            self.url_open(url)
        self.assertEqual(tx.state, 'done')
        with patch.object(type(tx), '_log_message_on_linked_documents', autospec=True) as log:
            self._post_webhook()
            self._post_webhook(self._webhook_payload(id=92705))
        self.assertEqual(tx.casso_txn_id, '92704')
        log.assert_called_once()

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_casso_tx()
        tx._set_canceled()
        self._post_webhook()
        self.assertEqual(tx.state, 'done')

    # --- polling fallback -----------------------------------------------------

    def test_find_transfer_matches_code_account_and_direction(self):
        tx = self._create_casso_tx()
        page = self._api_page(
            self._api_transfer(code='WEBZZZZ2222'),
            self._api_transfer(bankSubAccId='999'),
            self._api_transfer(amount=-20000),
            self._api_transfer(code='WEBABCD2345', bankSubAccId='', virtualAccount=NUMBER),
        )
        with patch(SEND, return_value=page) as send:
            data = self.casso._casso_find_transfer(tx)
        self.assertEqual(data, {'code': 'WEBABCD2345', 'amount': 20000})
        params = send.call_args.kwargs['params']
        self.assertEqual((params['pageSize'], params['page']), (100, 1))
        self.assertRegex(params['fromDate'], r'^\d{4}-\d{2}-\d{2}$')

    def test_find_transfer_reads_further_pages(self):
        tx = self._create_casso_tx()
        pages = [self._api_page(self._api_transfer(code='WEBZZZZ2222'), next_page=2),
                 self._api_page(self._api_transfer())]
        with patch(SEND, side_effect=pages) as send:
            self.assertEqual(self.casso._casso_find_transfer(tx)['amount'], 20000)
        self.assertEqual(send.call_count, 2)

    def test_find_transfer_without_a_key_does_not_call_casso(self):
        tx = self._create_casso_tx()
        self.casso.casso_api_key = False
        with patch(SEND) as send:
            self.assertIsNone(self.casso._casso_find_transfer(tx))
        send.assert_not_called()

    def test_api_url_and_headers(self):
        self.assertEqual(self.casso._build_request_url('/transactions'), 'https://oauth.casso.vn/v2/transactions')
        self.assertEqual(
            self.casso._build_request_headers('GET', '/transactions', {}), {'Authorization': 'Apikey key'})

    def test_api_errors_become_validation_errors(self):
        for body, message in (({'error': 401, 'message': 'Unauthorized'}, 'rejected the API key'),
                              ({'error': 5, 'message': 'boom'}, 'boom')):
            response = type('Response', (), {'json': lambda self_, body=body: body})()
            with self.assertRaisesRegex(ValidationError, message):
                self.casso._parse_response_content(response)
        ok = {'error': 0, 'data': {}}
        self.assertEqual(self.casso._parse_response_content(type('R', (), {'json': lambda s: ok})()), ok)

    def test_check_key_reports_whether_the_account_is_linked(self):
        for accounts, notification in (([{'bankSubAccId': NUMBER}], 'success'), ([{'bankSubAccId': '1'}], 'warning')):
            with patch(SEND, return_value={'error': 0, 'data': {'bankAccs': accounts}}):
                self.assertEqual(self.casso.action_casso_check_key()['params']['type'], notification)

    def test_check_button_is_for_administrators(self):
        # Public method, so any employee can call it by RPC: it calls the provider with the secret key.
        employee = new_test_user(self.env, 'vn_casso_employee', groups='base.group_user')
        with patch(SEND) as send, self.assertRaises(AccessError):
            self.casso.with_user(employee).action_casso_check_key()
        send.assert_not_called()

    # --- cron -----------------------------------------------------------------

    def _age(self, tx, **delta):
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id = %s",
            (Datetime.now() - timedelta(**delta), tx.id))
        self.env.invalidate_all()

    def test_cron_reads_the_transfers_once_for_all_the_pending_payments(self):
        paid, other, young, stale = (
            self._create_casso_tx(code=code, reference=ref)
            for code, ref in (('WEBPAYD2222', 'paid'), ('WEBTHER2222', 'other'),
                              ('WEBYUNG2222', 'young'), ('WEBSTALE222', 'stale')))
        for tx in (paid, other):
            self._age(tx, minutes=10)
        self._age(stale, hours=25)

        with patch(SEND, autospec=True, return_value=self._api_page(self._api_transfer(code='WEBPAYD2222'))) as send:
            self.env['payment.transaction']._cron_casso_sync_pending()
        self.assertEqual(send.call_count, 1)  # not one call per pending payment
        self.assertEqual(paid.state, 'done')
        self.assertEqual(other.state, 'pending')
        self.assertEqual(young.state, 'pending')
        self.assertEqual(stale.state, 'cancel')

    def test_cron_prefers_the_transfer_that_matches_the_amount(self):
        first, last = (
            self._create_casso_tx(code=code, reference=ref)
            for code, ref in (('WEBFARST222', 'first'), ('WEBLAST2222', 'last')))
        for tx in (first, last):
            self._age(tx, minutes=10)
        page = self._api_page(*(
            self._api_transfer(code=code, amount=amount)
            for code, amount in (('WEBFARST222', 20000), ('WEBFARST222', 2000),
                                 ('WEBLAST2222', 2000), ('WEBLAST2222', 20000))))

        with patch(SEND, autospec=True, return_value=page):
            self.env['payment.transaction']._cron_casso_sync_pending()
        self.assertEqual((first.state, last.state), ('done', 'done'))

    def test_cron_survives_the_provider_being_down(self):
        waiting, stale = (
            self._create_casso_tx(code=code, reference=ref)
            for code, ref in (('WEBWAT22222', 'waiting'), ('WEBSTALE222', 'stale')))
        self._age(waiting, minutes=10)
        self._age(stale, hours=25)

        with patch(SEND, autospec=True, side_effect=ValidationError("down")), \
                mute_logger('odoo.addons.payment_vn_casso.models.payment_transaction'):
            self.env['payment.transaction']._cron_casso_sync_pending()
        self.assertEqual(waiting.state, 'pending')
        self.assertEqual(stale.state, 'cancel')

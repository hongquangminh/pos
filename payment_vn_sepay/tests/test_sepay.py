import importlib.util
import json
from datetime import timedelta
from unittest.mock import patch

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_sepay import utils
from odoo.addons.payment_vn_sepay.controllers.main import SepayController
from odoo.addons.payment_vn_sepay.tests.common import API_KEY, NUMBER, SepayCommon
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Datetime
from odoo.tests import new_test_user, tagged
from odoo.tools import file_path, mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'


@tagged('post_install', '-at_install')
class SepayTest(SepayCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.sepay._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._get_compatible_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.sepay in providers, expected, currency.name)

    def _run_bank_migration(self, record, bin_):
        """A DB from before 19.0.1.1.0: the old `sepay_bank_bin` column holds the BIN, the new link is empty."""
        table = record._table
        self.env.cr.execute(f"ALTER TABLE {table} ADD COLUMN sepay_bank_bin varchar")
        self.env.cr.execute(
            f"UPDATE {table} SET sepay_bank_id = NULL, sepay_bank_bin = %s WHERE id = %s", (bin_, record.id))
        path = file_path('payment_vn_sepay/migrations/19.0.1.1.0/post-migration.py')
        spec = importlib.util.spec_from_file_location('sepay_post_migration', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, '19.0.1.0.1')
        record.invalidate_recordset()

    def test_migration_links_the_old_bin_to_the_bank_list(self):
        record = self.sepay
        self._run_bank_migration(record, '970415')
        self.assertEqual(record.sepay_bank_id, self.env.ref('l10n_vn_bank_list.bank_970415'))

    def test_migration_recreates_a_bank_deleted_from_the_list(self):
        record = self.sepay
        self.env['res.bank'].search([('bic', '=', '970415')]).unlink()
        self._run_bank_migration(record, '970415')
        self.assertEqual(record.sepay_bank_id.bic, '970415')

    def test_bank_must_have_a_napas_bin(self):
        swift = self.env['res.bank'].create(
            {'name': 'Foreign', 'bic': 'VCBVVNVX', 'country': self.env.ref('base.vn').id})
        with self.assertRaises(ValidationError):
            self.sepay.sepay_bank_id = swift

    def test_code_prefix_and_account_number_are_checked(self):
        with self.assertRaises(ValidationError):
            self.sepay.sepay_code_prefix = 'web'
        with self.assertRaises(ValidationError):
            self.sepay.sepay_account_number = '0011 001'

    def test_webhook_url_and_key_are_generated_on_install(self):
        provider = self.env.ref('payment_vn_sepay.payment_provider_sepay')
        self.assertTrue(provider.sepay_webhook_key)
        self.assertTrue(provider.sepay_webhook_url.endswith(f'/payment/sepay/webhook/{provider.id}'))

    # --- rendering ------------------------------------------------------------

    def test_rendering_gives_a_code_goes_pending_and_points_to_the_page(self):
        tx = self._create_transaction('redirect')
        values = tx._get_specific_rendering_values({})
        self.assertRegex(tx.provider_reference, r'^WEB[A-HJ-NP-Z2-9]{8}$')
        self.assertEqual(tx.state, 'pending')
        self.assertEqual(values, {'api_url': f'/payment/sepay/pay/{tx.id}/{tx._sepay_access_token()}'})

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_missing_bank_details_set_the_transaction_in_error(self):
        self.sepay.sepay_account_number = False
        tx = self._create_transaction('redirect')
        self.assertEqual(tx._get_specific_rendering_values({}), {})
        self.assertEqual(tx.state, 'error')

    def test_qr_carries_amount_account_and_memo(self):
        tx = self._create_sepay_tx()
        qr = tx._sepay_get_qr_payload()
        self.assertEqual(qr[-4:], utils.crc16_ccitt(qr[:-4]))
        self.assertIn('540520000', qr)
        self.assertIn(NUMBER, qr)
        self.assertIn('SEVQR WEBABCD2345', qr)
        self.sepay.sepay_sevqr = False
        self.assertNotIn('SEVQR', tx._sepay_get_qr_payload())

    # --- the QR page ----------------------------------------------------------

    def test_page_shows_the_payment_details(self):
        tx = self._create_sepay_tx()
        response = self.url_open(tx._sepay_get_page_url())
        self.assertEqual(response.status_code, 200)
        for text in ('SEVQR WEBABCD2345', NUMBER, 'Vietcombank', '/report/barcode/'):
            self.assertIn(text, response.text)

    def test_page_refuses_a_wrong_token(self):
        tx = self._create_sepay_tx()
        self.assertEqual(self.url_open(f'/payment/sepay/pay/{tx.id}/wrong').status_code, 404)
        self.assertEqual(self.url_open(f'/payment/sepay/state/{tx.id}/wrong').status_code, 404)

    def test_page_of_a_paid_transaction_goes_to_the_status_page(self):
        tx = self._create_sepay_tx()
        tx._set_done()
        response = self.url_open(tx._sepay_get_page_url())
        self.assertTrue(response.url.endswith('/payment/status'))

    def test_state_route_reports_the_state(self):
        tx = self._create_sepay_tx()
        url = f'{SepayController._state_url}/{tx.id}/{tx._sepay_access_token()}'
        self.assertEqual(self.url_open(url).json(), {'state': 'pending', 'final': False})
        tx._set_done()
        self.assertEqual(self.url_open(url).json(), {'state': 'done', 'final': True})

    def test_state_route_with_check_asks_sepay(self):
        tx = self._create_sepay_tx()
        url = f'{SepayController._state_url}/{tx.id}/{tx._sepay_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page(self._api_transfer())):
            self.assertEqual(self.url_open(url).json(), {'state': 'done', 'final': True})

    def test_state_route_asks_sepay_at_most_once_per_interval(self):
        tx = self._create_sepay_tx()
        url = f'{SepayController._state_url}/{tx.id}/{tx._sepay_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page()) as send:
            self.url_open(url)
            self.url_open(url)
            self.assertEqual(send.call_count, 1)
            tx.sepay_last_check -= timedelta(seconds=31)
            self.url_open(url)
            self.assertEqual(send.call_count, 2)

    @mute_logger('odoo.addons.payment_vn_sepay.controllers.main')
    def test_state_route_survives_sepay_being_down(self):
        tx = self._create_sepay_tx()
        url = f'{SepayController._state_url}/{tx.id}/{tx._sepay_access_token()}?check=1'
        with patch(SEND, side_effect=ValidationError("down")):
            self.assertEqual(self.url_open(url).json(), {'state': 'pending', 'final': False})

    # --- webhook --------------------------------------------------------------

    def _post_webhook(self, payload=None, auth=f'Apikey {API_KEY}', provider=None):
        headers = {'Content-Type': 'application/json'}
        if auth:
            headers['Authorization'] = auth
        url = f'{SepayController._webhook_url}/{(provider or self.sepay).id}'
        return self.url_open(self._build_url(url), data=json.dumps(payload or self._webhook_payload()),
                             headers=headers)

    def test_webhook_with_a_body_that_is_not_json_is_a_400_not_an_error(self):
        url = self._build_url(f'{SepayController._webhook_url}/{self.sepay.id}')
        headers = {'Content-Type': 'application/json', 'Authorization': f'Apikey {API_KEY}'}
        for body in ('not json', b'\xff\xfe'):
            self.assertEqual(self.url_open(url, data=body, headers=headers).status_code, 400, body)

    def test_webhook_confirms_the_transaction(self):
        tx = self._create_sepay_tx()
        self.assertEqual(self._post_webhook().status_code, 200)
        self.assertEqual(tx.state, 'done')

    def test_webhook_finds_the_code_after_a_bank_tag_that_looks_like_the_prefix(self):
        self.sepay.sepay_code_prefix = 'MB'
        tx = self._create_sepay_tx(code='MBK7Q2M9XW')
        self._post_webhook(self._webhook_payload(content='MBVCB.7712345678.MBK7Q2M9XW chuyen tien'))
        self.assertEqual(tx.state, 'done')

    def test_webhook_reads_the_code_field_too(self):
        tx = self._create_sepay_tx()
        self._post_webhook(self._webhook_payload(code=None, content='no code here') | {'code': 'WEBABCD2345'})
        self.assertEqual(tx.state, 'done')

    @mute_logger('odoo.addons.payment_vn_sepay.controllers.main')
    def test_webhook_with_a_bad_key_is_refused(self):
        tx = self._create_sepay_tx()
        for auth in (None, 'Apikey nope', f'Bearer {API_KEY}'):
            self.assertEqual(self._post_webhook(auth=auth).status_code, 403, auth)
        self.assertEqual(tx.state, 'pending')

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_webhook_short_payment_is_an_error(self):
        tx = self._create_sepay_tx()
        self._post_webhook(self._webhook_payload(transferAmount=2000))
        self._post_webhook(self._webhook_payload(transferAmount=2000))
        self.assertEqual(tx.state, 'error')

    @mute_logger('odoo.addons.payment_vn_sepay.models.payment_transaction')
    def test_webhook_for_something_else_is_acknowledged_and_ignored(self):
        tx = self._create_sepay_tx()
        for values in (
            {'transferType': 'out'}, {'accountNumber': '999', 'subAccount': None}, {'content': 'no code'},
            {'content': 'SEVQR WEBZZZZ2222'}, {'id': None},
        ):
            self.assertEqual(self._post_webhook(self._webhook_payload(**values)).status_code, 200, values)
        self.assertEqual(tx.state, 'pending')

    def test_webhook_matches_the_virtual_account(self):
        tx = self._create_sepay_tx()
        self._post_webhook(self._webhook_payload(accountNumber='0000', subAccount=NUMBER))
        self.assertEqual(tx.state, 'done')

    def test_webhook_does_not_cross_providers(self):
        other = self.sepay.copy({'name': 'Other SePay', 'sepay_webhook_key': 'other-key'})
        tx = self._create_sepay_tx()
        self._post_webhook(auth='Apikey other-key', provider=other)
        self.assertEqual(tx.state, 'pending')

    def test_webhook_replay_changes_nothing(self):
        tx = self._create_sepay_tx()
        self._post_webhook()
        with patch.object(type(tx), '_log_message_on_linked_documents', autospec=True) as log:
            self._post_webhook()
        self.assertEqual(tx.state, 'done')
        self.assertEqual(tx.sepay_txn_id, '92704')
        log.assert_not_called()

    def test_a_second_transfer_with_the_same_code_leaves_a_note_on_the_order(self):
        tx = self._create_sepay_tx()
        self._post_webhook()
        with patch.object(type(tx), '_log_message_on_linked_documents', autospec=True) as log:
            self._post_webhook(self._webhook_payload(id=92705))
        self.assertEqual(tx.state, 'done')
        log.assert_called_once()
        self.assertIn('paid twice', log.call_args.args[1])
        self.assertIn('92705', log.call_args.args[1])

    def test_the_webhook_of_a_transfer_found_by_polling_only_names_it(self):
        tx = self._create_sepay_tx()
        url = f'{SepayController._state_url}/{tx.id}/{tx._sepay_access_token()}?check=1'
        with patch(SEND, return_value=self._api_page(self._api_transfer())):
            self.url_open(url)
        self.assertEqual(tx.state, 'done')
        with patch.object(type(tx), '_log_message_on_linked_documents', autospec=True) as log:
            self._post_webhook()
            self._post_webhook(self._webhook_payload(id=92705))
        self.assertEqual(tx.sepay_txn_id, '92704')
        log.assert_called_once()

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_sepay_tx()
        tx._set_canceled()
        self._post_webhook()
        self.assertEqual(tx.state, 'done')

    # --- polling fallback -----------------------------------------------------

    def test_find_transfer_matches_code_account_and_direction(self):
        tx = self._create_sepay_tx()
        page = self._api_page(
            self._api_transfer(code='WEBZZZZ2222'),
            self._api_transfer(account_number='999'),
            self._api_transfer(amount_in=0),
            self._api_transfer(code='WEBABCD2345', va=None, account_number=NUMBER),
        )
        with patch(SEND, return_value=page) as send:
            data = self.sepay._sepay_find_transfer(tx)
        self.assertEqual(data, {'code': 'WEBABCD2345', 'amount': 20000})
        params = send.call_args.kwargs['params']
        self.assertEqual((params['transfer_type'], params['per_page']), ('in', 100))

    def test_find_transfer_reads_further_pages(self):
        tx = self._create_sepay_tx()
        pages = [self._api_page(self._api_transfer(code='WEBZZZZ2222'), has_more=True),
                 self._api_page(self._api_transfer())]
        with patch(SEND, side_effect=pages) as send:
            self.assertEqual(self.sepay._sepay_find_transfer(tx)['amount'], 20000)
        self.assertEqual(send.call_count, 2)

    def test_find_transfer_without_a_token_does_not_call_sepay(self):
        tx = self._create_sepay_tx()
        self.sepay.sepay_api_token = False
        with patch(SEND) as send:
            self.assertIsNone(self.sepay._sepay_find_transfer(tx))
        send.assert_not_called()

    def test_api_urls_follow_the_environment(self):
        self.assertEqual(self.sepay._build_request_url('/transactions'), 'https://userapi.sepay.vn/v2/transactions')
        self.sepay.sepay_environment = 'test'
        self.assertEqual(
            self.sepay._build_request_url('/transactions'), 'https://userapi-sandbox.sepay.vn/v2/transactions')
        self.assertEqual(
            self.sepay._build_request_headers('GET', '/transactions', {}), {'Authorization': 'Bearer token'})

    def test_check_button_is_for_administrators(self):
        # Public method, so any employee can call it by RPC: it calls the provider with the secret key.
        employee = new_test_user(self.env, 'vn_sepay_employee', groups='base.group_user')
        with patch(SEND) as send, self.assertRaises(AccessError):
            self.sepay.with_user(employee).action_sepay_check_token()
        send.assert_not_called()

    # --- cron -----------------------------------------------------------------

    def _age(self, tx, **delta):
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id = %s",
            (Datetime.now() - timedelta(**delta), tx.id))
        self.env.invalidate_all()

    def test_cron_reads_the_transfers_once_for_all_the_pending_payments(self):
        paid, other, young, stale = (
            self._create_sepay_tx(code=code, reference=ref)
            for code, ref in (('WEBPAYD2222', 'paid'), ('WEBTHER2222', 'other'),
                              ('WEBYUNG2222', 'young'), ('WEBSTALE222', 'stale')))
        for tx in (paid, other):
            self._age(tx, minutes=10)
        self._age(stale, hours=25)

        with patch(SEND, autospec=True, return_value=self._api_page(self._api_transfer(code='WEBPAYD2222'))) as send:
            self.env['payment.transaction']._cron_sepay_sync_pending()
        self.assertEqual(send.call_count, 1)  # not one call per pending payment
        self.assertEqual(paid.state, 'done')
        self.assertEqual(other.state, 'pending')
        self.assertEqual(young.state, 'pending')
        self.assertEqual(stale.state, 'cancel')

    def test_cron_prefers_the_transfer_that_matches_the_amount(self):
        first, last = (
            self._create_sepay_tx(code=code, reference=ref)
            for code, ref in (('WEBFARST222', 'first'), ('WEBLAST2222', 'last')))
        for tx in (first, last):
            self._age(tx, minutes=10)
        page = self._api_page(*(
            self._api_transfer(code=code, amount_in=amount)
            for code, amount in (('WEBFARST222', 20000), ('WEBFARST222', 2000),
                                 ('WEBLAST2222', 2000), ('WEBLAST2222', 20000))))

        with patch(SEND, autospec=True, return_value=page):
            self.env['payment.transaction']._cron_sepay_sync_pending()
        self.assertEqual((first.state, last.state), ('done', 'done'))

    def test_cron_survives_the_provider_being_down(self):
        waiting, stale = (
            self._create_sepay_tx(code=code, reference=ref)
            for code, ref in (('WEBWAT22222', 'waiting'), ('WEBSTALE222', 'stale')))
        self._age(waiting, minutes=10)
        self._age(stale, hours=25)

        with patch(SEND, autospec=True, side_effect=ValidationError("down")), \
                mute_logger('odoo.addons.payment_vn_sepay.models.payment_transaction'):
            self.env['payment.transaction']._cron_sepay_sync_pending()
        self.assertEqual(waiting.state, 'pending')
        self.assertEqual(stale.state, 'cancel')

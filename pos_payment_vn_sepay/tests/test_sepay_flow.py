import importlib.util
import json
from unittest.mock import MagicMock, patch

from odoo.addons.pos_payment_vn_base import vietqr
from odoo.addons.pos_payment_vn_base.models.vn_payment_account import VnProviderDown
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tools import file_path, mute_logger

KEY = 'webhook-key'
NUMBER = '0011001234567'
CODE = 'POSABCD2345'


@tagged('post_install', '-at_install')
class TestSepayFlow(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'sepay', 'sepay_bank_id': cls.env.ref('l10n_vn_bank_list.bank_970436').id,
            'sepay_account_number': NUMBER, 'sepay_webhook_key': KEY, 'sepay_api_token': 'token',
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})
        cls.intent = cls.env['vn.payment.intent'].create({
            'account_id': cls.account.id, 'config_id': cls.config.id, 'amount': 2000, 'provider_ref': CODE,
        })

    def _payload(self, **kw):
        return {
            'id': 92704, 'gateway': 'Vietcombank', 'transactionDate': '2026-11-06 11:08:33',
            'accountNumber': NUMBER, 'subAccount': '', 'code': CODE, 'content': f'{CODE} chuyen tien',
            'transferType': 'in', 'description': '', 'transferAmount': 2000, 'accumulated': 105000,
            'referenceCode': 'FT26000001', **kw,
        }

    def _post(self, auth=f'Apikey {KEY}', **kw):
        headers = {'Content-Type': 'application/json'}
        if auth:
            headers['Authorization'] = auth
        return self.url_open(
            f'/vn_pay/sepay/{self.account.id}/webhook', data=json.dumps(self._payload(**kw)), headers=headers)

    def _state(self, intent=None):
        intent = intent or self.intent
        intent.invalidate_recordset()
        return intent.state

    def test_webhook_finds_the_code_after_a_bank_tag_that_looks_like_the_prefix(self):
        self._post(code=None, content=f'POSVCB.NNNNNNNN.{CODE} chuyen tien')
        self.assertEqual(self._state(), 'paid')

    # ---- QR -------------------------------------------------------------------

    def test_create_payment_sets_code_and_a_valid_qr(self):
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 15000})
        self.account._create_payment(intent)
        self.assertRegex(intent.provider_ref, r'^POS[A-HJ-NP-Z2-9]{8}$')
        self.assertEqual(intent.qr_code[-4:], vietqr.crc16_ccitt(intent.qr_code[:-4]))
        self.assertIn(intent.provider_ref, intent.qr_code)
        self.assertIn('540515000', intent.qr_code)
        self.assertIn(f"SEVQR {intent.provider_ref}", intent.qr_code)

    def test_sevqr_can_be_switched_off(self):
        self.account.sepay_sevqr = False
        intent = self.env['vn.payment.intent'].create({
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 15000})
        self.account._create_payment(intent)
        self.assertIn(intent.provider_ref, intent.qr_code)
        self.assertNotIn('SEVQR', intent.qr_code)

    def test_create_payment_needs_a_bank(self):
        account = self.account.copy({'sepay_bank_id': False})
        with self.assertRaises(UserError):
            account._create_payment(self.intent)

    def _run_bank_migration(self, record, bin_):
        """A DB from before 19.0.1.1.0: the old `sepay_bank_bin` column holds the BIN, the new link is empty."""
        table = record._table
        self.env.cr.execute(f"ALTER TABLE {table} ADD COLUMN sepay_bank_bin varchar")
        self.env.cr.execute(
            f"UPDATE {table} SET sepay_bank_id = NULL, sepay_bank_bin = %s WHERE id = %s", (bin_, record.id))
        path = file_path('pos_payment_vn_sepay/migrations/19.0.1.1.0/post-migration.py')
        spec = importlib.util.spec_from_file_location('sepay_post_migration', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, '19.0.1.0.1')
        record.invalidate_recordset()

    def test_migration_links_the_old_bin_to_the_bank_list(self):
        record = self.account
        self._run_bank_migration(record, '970415')
        self.assertEqual(record.sepay_bank_id, self.env.ref('l10n_vn_bank_list.bank_970415'))

    def test_migration_recreates_a_bank_deleted_from_the_list(self):
        record = self.account
        self.env['res.bank'].search([('bic', '=', '970415')]).unlink()
        self._run_bank_migration(record, '970415')
        self.assertEqual(record.sepay_bank_id.bic, '970415')

    def test_bank_must_have_a_napas_bin(self):
        swift = self.env['res.bank'].create(
            {'name': 'Foreign', 'bic': 'VCBVVNVX', 'country': self.env.ref('base.vn').id})
        with self.assertRaises(ValidationError):
            self.account.sepay_bank_id = swift

    def test_prefix_must_be_2_to_5_capital_letters(self):
        for prefix in ('P', 'POSTAL', 'pos', 'P0S', False):
            with self.assertRaises(ValidationError, msg=str(prefix)):
                self.account.sepay_code_prefix = prefix

    def test_account_number_has_no_spaces(self):
        with self.assertRaises(ValidationError):
            self.account.sepay_account_number = '0011 0012 3456'

    # ---- webhook --------------------------------------------------------------

    def test_paid_and_replay_is_idempotent(self):
        self.assertEqual(self._post().status_code, 200)
        self.assertEqual((self._state(), self.intent.provider_txn_id), ('paid', '92704'))
        self.assertEqual(self._post().status_code, 200)
        self.assertEqual(self._state(), 'paid')
        self.assertEqual(self.env['vn.payment.intent'].search_count([('provider_ref', 'like', CODE)]), 1)

    def test_response_is_what_sepay_expects(self):
        response = self._post()
        self.assertEqual((response.status_code, response.json()), (200, {'success': True}))

    def test_wrong_or_missing_key_is_rejected(self):
        for auth in ('Apikey wrong', f'Bearer {KEY}', KEY, None):
            self.assertEqual(self._post(auth=auth).status_code, 401, auth)
        self.assertEqual(self._state(), 'pending')

    def test_code_is_found_in_content_when_sepay_did_not_extract_it(self):
        self._post(code=None, content='posabcd 2345 FT26000001 chuyen tien')
        self.assertEqual(self._state(), 'paid')

    def test_wrong_amount_needs_a_person(self):
        self._post(transferAmount=1500)
        self.assertEqual((self._state(), self.intent.paid_amount), ('mismatch', 1500))

    def test_outgoing_transfer_is_ignored(self):
        self.assertEqual(self._post(transferType='out').status_code, 200)
        self.assertEqual(self._state(), 'pending')

    def test_other_bank_account_is_ignored(self):
        self.assertEqual(self._post(accountNumber='999').status_code, 200)
        self.assertEqual(self._state(), 'pending')

    def test_virtual_account_matches_on_sub_account(self):
        self.account.sepay_account_number = 'VCB0011ABC002'
        self._post(accountNumber=NUMBER, subAccount='VCB0011ABC002')
        self.assertEqual(self._state(), 'paid')

    def test_unknown_or_missing_code_still_gets_2xx(self):
        self.assertEqual(self._post(code='POSZZZZ9999', content='x').status_code, 200)
        self.assertEqual(self._post(code=None, content='tien an trua').status_code, 200)
        self.assertEqual(self._post(id=None).status_code, 200)
        self.assertEqual(self._state(), 'pending')

    def test_payment_on_cancelled_intent_is_not_lost(self):
        self.intent.state = 'cancelled'
        self._post()
        self.assertEqual(self._state(), 'mismatch')

    def test_second_transfer_with_the_same_code_is_recorded_not_dropped(self):
        self._post(id=1)
        self._post(id=2)
        self._post(id=2)  # replay of the extra transfer
        self.assertEqual((self._state(), self.intent.provider_txn_id), ('paid', '1'))
        extra = self.env['vn.payment.intent'].search([('provider_ref', '=', f'{CODE}#2')])
        self.assertEqual((len(extra), extra.state), (1, 'mismatch'))

    # ---- API fallback (SePay API v2) -------------------------------------------

    def _api(self, transactions, status=200, has_more=False):
        response = MagicMock(status_code=status)
        response.json.return_value = {
            'status': 'success' if status == 200 else 'error', 'message': 'boom', 'data': transactions,
            'meta': {'pagination': {'total': 1, 'has_more': has_more}}}
        return patch('requests.get', return_value=response)

    def _tx(self, **kw):
        return {'id': 'a1b2c3d4-0000-0000-0000-000000000001', 'account_number': NUMBER, 'va': None,
                'amount_in': 2000, 'amount_out': 0, 'code': None, 'transfer_type': 'in',
                'transaction_content': f'{CODE} an trua', **kw}

    def test_query_finds_the_transfer_and_the_webhook_then_names_it(self):
        with self._api([self._tx(id='other', transaction_content='other'), self._tx()]) as get:
            self.intent._apply_query()
        self.assertEqual(get.call_args.args[0], 'https://userapi.sepay.vn/v2/transactions')
        self.assertEqual(get.call_args.kwargs['headers'], {'Authorization': 'Bearer token'})
        self.assertEqual(get.call_args.kwargs['params']['transfer_type'], 'in')
        self.assertEqual((self._state(), self.intent.provider_txn_id, self.intent.paid_amount), ('paid', False, 2000))
        self._post(id=49682)  # v2 ids are UUIDs, so the webhook's number is only attached here
        self.assertEqual((self._state(), self.intent.provider_txn_id), ('paid', '49682'))
        self.assertFalse(self.env['vn.payment.intent'].search([('provider_ref', 'like', '#')]))

    def test_query_reads_next_pages(self):
        def page(txs, more):
            response = MagicMock(status_code=200)
            response.json.return_value = {'status': 'success', 'data': txs, 'meta': {'pagination': {'has_more': more}}}
            return response
        pages = [page([self._tx(transaction_content='x')], True), page([self._tx()], False)]
        with patch('requests.get',
                   side_effect=pages) as get:
            self.intent._apply_query()
        self.assertEqual([c.kwargs['params']['page'] for c in get.call_args_list], [1, 2])
        self.assertEqual(self._state(), 'paid')

    def test_query_ignores_other_accounts_and_empty_amounts(self):
        with self._api([self._tx(account_number='999'), self._tx(amount_in=0)]):
            self.intent._apply_query()
        self.assertEqual(self._state(), 'pending')

    def test_query_matches_virtual_account(self):
        self.account.sepay_account_number = 'VCB0011ABC002'
        with self._api([self._tx(va='VCB0011ABC002')]):
            self.intent._apply_query()
        self.assertEqual(self._state(), 'paid')

    def test_query_amount_mismatch(self):
        with self._api([self._tx(amount_in=1500)]):
            self.intent._apply_query()
        self.assertEqual(self._state(), 'mismatch')

    def test_query_without_token_does_nothing(self):
        self.account.sepay_api_token = False
        with self._api([self._tx()]) as get:
            self.intent._apply_query()
        get.assert_not_called()
        self.assertEqual(self._state(), 'pending')

    def _more_pending(self, *codes):
        return self.env['vn.payment.intent'].create([{
            'account_id': self.account.id, 'config_id': self.config.id, 'amount': 2000, 'provider_ref': code,
        } for code in codes])

    def test_cron_reads_the_transfer_list_once_for_all_pending_intents(self):
        others = self._more_pending('POSOTHER0002', 'POSOTHER0003')
        with self._api([self._tx()]) as get:
            self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(get.call_count, 1)  # not one walk per pending QR
        self.assertEqual(self._state(), 'paid')
        self.assertEqual(others.mapped('state'), ['pending', 'pending'])

    def test_cron_does_not_ask_again_after_the_provider_refused(self):
        self._more_pending('POSOTHER0002', 'POSOTHER0003')
        with self._api([], status=500) as get:
            self.env['vn.payment.intent']._cron_poll_pending()
        self.assertEqual(get.call_count, 1)
        self.assertEqual(self._state(), 'pending')

    def test_test_mode_uses_the_sandbox_host(self):
        self.account.sepay_environment = 'test'
        with self._api([]) as get:
            self.account._vn_check_credentials()
        self.assertEqual(get.call_args.args[0], 'https://userapi-sandbox.sepay.vn/v2/bank-accounts')

    def test_rejected_token_says_so(self):
        response = MagicMock(status_code=401)
        response.json.return_value = {'status': 'error', 'message': 'Missing Authorization header'}
        with patch('requests.get', return_value=response):
            with self.assertRaisesRegex(UserError, 'rejected the API token'):
                self.account._vn_check_credentials()

    def test_check_reports_a_working_token_and_a_missing_one(self):
        with self._api([]):
            self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['ok'])
        self.account.sepay_api_token = False
        self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['warn'])
        self.account.sepay_webhook_key = False
        self.assertEqual([level for level, _text in self.account._vn_check_credentials()], ['fail', 'warn'])

    def test_cancel_refuses_when_the_money_is_already_there(self):
        with self._api([self._tx()]) as get:
            self.intent._cancel()
        self.assertEqual(self._state(), 'paid')
        self.assertEqual(get.call_count, 1)  # one lookup, not one in the adapter and one in the base cancel

    def test_cancel_works_when_sepay_is_down(self):
        with self._api([], status=500):
            self.intent._cancel()
        self.assertEqual(self._state(), 'cancelled')

    @mute_logger('odoo.addons.pos_payment_vn_base.models.vn_payment_account')
    def test_a_server_error_or_an_unexpected_body_is_not_a_crash(self):
        with self._api([], status=502), self.assertRaisesRegex(VnProviderDown, 'SePay is not reachable right now'):
            self.account._sepay_get('/transactions')
        response = MagicMock(status_code=200)
        response.json.return_value = ['not', 'an', 'object']
        with patch('requests.get', return_value=response), self.assertRaisesRegex(UserError, 'refused the request'):
            self.account._sepay_get('/transactions')

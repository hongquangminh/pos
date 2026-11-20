import importlib.util
import json
from unittest.mock import MagicMock, patch

from lxml import etree
from odoo.addons.pos_payment_vn_base import vietqr
from odoo.addons.pos_payment_vn_base.models.vn_payment_account import VnProviderDown
from odoo.addons.pos_payment_vn_casso import utils
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tools import file_path, mute_logger

SECRET = 'casso-secret'
NUMBER = '0011001234567'
CODE = 'POSABCD2345'
API = 'requests.get'


@tagged('post_install', '-at_install')
class TestCassoFlow(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Store A', 'provider': 'casso', 'casso_bank_id': cls.env.ref('l10n_vn_bank_list.bank_970436').id,
            'casso_account_number': NUMBER, 'casso_webhook_secret': SECRET, 'casso_api_key': 'key',
        })
        cls.config = cls.env['pos.config'].create({'name': 'Store A POS'})
        cls.intent = cls.env['vn.payment.intent'].create({
            'account_id': cls.account.id, 'config_id': cls.config.id, 'amount': 2000, 'provider_ref': CODE,
        })

    def _payload(self, **kw):
        data = {
            'id': 92704, 'reference': 'FT26000001', 'description': f'{CODE} chuyen tien', 'amount': 2000,
            'runningBalance': 105000, 'transactionDateTime': '2026-11-08 11:08:33', 'accountNumber': NUMBER,
            'bankName': 'Vietcombank', 'bankAbbreviation': 'VCB', 'virtualAccountNumber': '',
            'virtualAccountName': '', 'counterAccountName': 'NGUYEN VAN A', 'counterAccountNumber': '888',
            'counterAccountBankId': '970415', 'counterAccountBankName': 'VietinBank', **kw,
        }
        return {'error': 0, 'data': data}

    def _post(self, secret=SECRET, payload=None, **kw):
        payload = payload or self._payload(**kw)
        headers = {'Content-Type': 'application/json'}
        if secret:
            signature = utils.casso_signature(secret, '1731000000000', payload)
            headers['X-Casso-Signature'] = f"t=1731000000000,v1={signature}"
        return self.url_open(f'/vn_pay/casso/{self.account.id}/webhook', data=json.dumps(payload), headers=headers)

    def _state(self, intent=None):
        intent = intent or self.intent
        intent.invalidate_recordset()
        return intent.state

    def test_webhook_finds_the_code_after_a_bank_tag_that_looks_like_the_prefix(self):
        self._post(description=f'POSVCB.NNNNNNNN.{CODE} chuyen tien')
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

    def test_create_payment_needs_a_bank(self):
        account = self.account.copy({'casso_bank_id': False})
        with self.assertRaises(UserError):
            account._create_payment(self.intent)

    def _run_bank_migration(self, record, bin_):
        """A DB from before 19.0.1.1.0: the old `casso_bank_bin` column holds the BIN, the new link is empty."""
        table = record._table
        self.env.cr.execute(f"ALTER TABLE {table} ADD COLUMN casso_bank_bin varchar")
        self.env.cr.execute(
            f"UPDATE {table} SET casso_bank_id = NULL, casso_bank_bin = %s WHERE id = %s", (bin_, record.id))
        path = file_path('pos_payment_vn_casso/migrations/19.0.1.1.0/post-migration.py')
        spec = importlib.util.spec_from_file_location('casso_post_migration', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, '19.0.1.0.1')
        record.invalidate_recordset()

    def test_migration_links_the_old_bin_to_the_bank_list(self):
        record = self.account
        self._run_bank_migration(record, '970415')
        self.assertEqual(record.casso_bank_id, self.env.ref('l10n_vn_bank_list.bank_970415'))

    def test_migration_recreates_a_bank_deleted_from_the_list(self):
        record = self.account
        self.env['res.bank'].search([('bic', '=', '970415')]).unlink()
        self._run_bank_migration(record, '970415')
        self.assertEqual(record.casso_bank_id.bic, '970415')

    def test_bank_must_have_a_napas_bin(self):
        swift = self.env['res.bank'].create(
            {'name': 'Foreign', 'bic': 'VCBVVNVX', 'country': self.env.ref('base.vn').id})
        with self.assertRaises(ValidationError):
            self.account.casso_bank_id = swift

    def test_prefix_must_be_2_to_5_capital_letters(self):
        for prefix in ('P', 'POSTAL', 'pos', 'P0S', False):
            with self.assertRaises(ValidationError, msg=str(prefix)):
                self.account.casso_code_prefix = prefix

    def test_account_number_has_no_spaces(self):
        with self.assertRaises(ValidationError):
            self.account.casso_account_number = '0011 0012 3456'

    # ---- webhook --------------------------------------------------------------

    def test_paid_and_replay_is_idempotent(self):
        self.assertEqual(self._post().status_code, 200)
        self.assertEqual((self._state(), self.intent.provider_txn_id), ('paid', '92704'))
        self.assertEqual(self._post().status_code, 200)
        self.assertEqual(self._state(), 'paid')
        self.assertEqual(self.env['vn.payment.intent'].search_count([('provider_ref', 'like', CODE)]), 1)

    def test_response_is_what_casso_strict_mode_expects(self):
        response = self._post()
        self.assertEqual((response.status_code, response.json()), (200, {'success': True}))

    def test_bad_signature_or_missing_secret_is_rejected(self):
        self.assertEqual(self._post(secret='wrong').status_code, 401)
        self.assertEqual(self._post(secret=None).status_code, 401)
        self.account.casso_webhook_secret = False
        self.assertEqual(self._post(secret='').status_code, 401)
        self.assertEqual(self._state(), 'pending')

    def test_tampered_amount_is_rejected(self):
        payload = self._payload()
        header = f"t=1731000000000,v1={utils.casso_signature(SECRET, '1731000000000', payload)}"
        payload['data']['amount'] = 1
        response = self.url_open(
            f'/vn_pay/casso/{self.account.id}/webhook', data=json.dumps(payload),
            headers={'Content-Type': 'application/json', 'X-Casso-Signature': header})
        self.assertEqual(response.status_code, 401)

    def test_code_is_found_in_a_memo_the_bank_altered(self):
        self._post(description='posabcd 2345 FT26000001 chuyen tien')
        self.assertEqual(self._state(), 'paid')

    def test_wrong_amount_needs_a_person(self):
        self._post(amount=1500)
        self.assertEqual((self._state(), self.intent.paid_amount), ('mismatch', 1500))

    def test_outgoing_transfer_is_ignored(self):
        self.assertEqual(self._post(amount=-2000).status_code, 200)
        self.assertEqual(self._state(), 'pending')

    def test_other_bank_account_is_ignored(self):
        self.assertEqual(self._post(accountNumber='999').status_code, 200)
        self.assertEqual(self._state(), 'pending')

    def test_virtual_account_matches(self):
        self.account.casso_account_number = 'VCB0011ABC002'
        self._post(virtualAccountNumber='VCB0011ABC002')
        self.assertEqual(self._state(), 'paid')

    def test_test_call_unknown_code_and_error_payloads_still_get_2xx(self):
        self.assertEqual(self._post(id=0, description='giao dich thu nghiem').status_code, 200)
        self.assertEqual(self._post(description='POSZZZZ9999').status_code, 200)
        self.assertEqual(self._post(description='tien an trua').status_code, 200)
        self.assertEqual(self._post(payload={'error': 1, 'data': None}).status_code, 200)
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

    # ---- API fallback (Casso API v2) -------------------------------------------

    def _api(self, records, status=200, next_page=None, error=0):
        response = MagicMock(status_code=status)
        response.json.return_value = {
            'error': error, 'message': 'boom',
            'data': {'page': 1, 'nextPage': next_page, 'records': records}}
        return patch(API, return_value=response)

    def _tx(self, **kw):
        return {'id': 5789, 'tid': 'FT1', 'description': f'{CODE} an trua', 'amount': 2000,
                'bankSubAccId': NUMBER, 'virtualAccount': '', **kw}

    def test_query_finds_the_transfer_and_the_webhook_then_names_it(self):
        with self._api([self._tx(description='other'), self._tx()]) as get:
            self.intent._apply_query()
        self.assertEqual(get.call_args.args[0], 'https://oauth.casso.vn/v2/transactions')
        self.assertEqual(get.call_args.kwargs['headers'], {'Authorization': 'Apikey key'})
        self.assertRegex(get.call_args.kwargs['params']['fromDate'], r'^\d{4}-\d{2}-\d{2}$')
        self.assertEqual((self._state(), self.intent.provider_txn_id, self.intent.paid_amount), ('paid', False, 2000))
        self._post(id=49682)
        self.assertEqual((self._state(), self.intent.provider_txn_id), ('paid', '49682'))
        self.assertFalse(self.env['vn.payment.intent'].search([('provider_ref', 'like', '#')]))

    def test_query_reads_next_pages(self):
        def page(records, next_page):
            response = MagicMock(status_code=200)
            response.json.return_value = {'error': 0, 'data': {'nextPage': next_page, 'records': records}}
            return response
        pages = [page([self._tx(description='x')], 2), page([self._tx()], None)]
        with patch(API, side_effect=pages) as get:
            self.intent._apply_query()
        self.assertEqual([c.kwargs['params']['page'] for c in get.call_args_list], [1, 2])
        self.assertEqual(self._state(), 'paid')

    def test_query_ignores_outgoing_and_other_accounts(self):
        with self._api([self._tx(bankSubAccId='999'), self._tx(amount=-2000)]):
            self.intent._apply_query()
        self.assertEqual(self._state(), 'pending')

    def test_query_matches_virtual_account(self):
        self.account.casso_account_number = 'VCB0011ABC002'
        with self._api([self._tx(bankSubAccId=NUMBER, virtualAccount='VCB0011ABC002')]):
            self.intent._apply_query()
        self.assertEqual(self._state(), 'paid')

    def test_query_amount_mismatch(self):
        with self._api([self._tx(amount=1500)]):
            self.intent._apply_query()
        self.assertEqual(self._state(), 'mismatch')

    def test_query_without_key_does_nothing(self):
        self.account.casso_api_key = False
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

    def test_check_says_whether_the_account_is_linked(self):
        def user_info(accounts):
            response = MagicMock(status_code=200)
            response.json.return_value = {'error': 0, 'data': {'bankAccs': accounts}}
            return patch(API, return_value=response)
        def levels():
            return [level for level, _text in self.account._vn_check_credentials()]
        with user_info([{'bankSubAccId': NUMBER}]) as get:
            self.assertEqual(levels(), ['ok'])
        self.assertEqual(get.call_args.args[0], 'https://oauth.casso.vn/v2/userInfo')
        with user_info([{'bankSubAccId': '999'}]):
            self.assertEqual(levels(), ['warn'])
        self.account.casso_webhook_secret = False
        with user_info([{'bankSubAccId': NUMBER}]):
            self.assertEqual(levels(), ['fail', 'ok'])
        self.account.casso_api_key = False
        self.assertEqual(levels(), ['fail', 'warn'])

    def test_rejected_key_says_so(self):
        response = MagicMock(status_code=401)
        response.json.return_value = {'error': 401, 'message': 'Unauthorized Access', 'data': None}
        with patch(API, return_value=response), self.assertRaisesRegex(UserError, 'rejected the API key'):
            self.account._vn_check_credentials()

    def test_cancel_refuses_when_the_money_is_already_there(self):
        with self._api([self._tx()]) as get:
            self.intent._cancel()
        self.assertEqual(self._state(), 'paid')
        self.assertEqual(get.call_count, 1)  # one lookup, not one in the adapter and one in the base cancel

    def test_cancel_works_when_casso_is_down(self):
        with self._api([], status=500):
            self.intent._cancel()
        self.assertEqual(self._state(), 'cancelled')

    def test_form_requires_the_webhook_secret(self):
        arch = self.env['vn.payment.account'].get_view(view_type='form')['arch']
        node = etree.fromstring(arch).xpath("//field[@name='casso_webhook_secret']")[0]
        self.assertEqual(node.get('required'), "provider == 'casso'")

    @mute_logger('odoo.addons.pos_payment_vn_base.models.vn_payment_account')
    def test_a_server_error_or_an_unexpected_body_is_not_a_crash(self):
        with self._api([], status=502), self.assertRaisesRegex(VnProviderDown, 'Casso is not reachable right now'):
            self.account._casso_get('/transactions')
        response = MagicMock(status_code=200)
        response.json.return_value = ['not', 'an', 'object']
        with patch('requests.get', return_value=response), self.assertRaisesRegex(UserError, 'refused the request'):
            self.account._casso_get('/transactions')

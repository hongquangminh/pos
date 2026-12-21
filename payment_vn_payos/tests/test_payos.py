import json
from unittest.mock import patch

import requests
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_payos import utils
from odoo.addons.payment_vn_payos.controllers.main import PayosController
from odoo.addons.payment_vn_payos.tests.common import CHECKSUM_KEY, PayosCommon
from odoo.exceptions import ValidationError
from odoo.fields import Datetime
from odoo.tests import tagged
from odoo.tools import mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
REQUEST = 'odoo.addons.payment.models.payment_provider.requests.request'


@tagged('post_install', '-at_install')
class PayosTest(PayosCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.payos._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._get_compatible_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.payos in providers, expected, currency.name)

    # --- payment link ---------------------------------------------------------

    def test_payment_request_payload(self):
        tx = self._create_transaction('redirect', reference='INV/2026/00001')
        payload = tx._payos_prepare_payment_request_payload()
        self.assertIsInstance(payload['orderCode'], int)
        self.assertLess(payload['orderCode'], 2**53)
        self.assertEqual(payload['amount'], 20000)
        self.assertEqual(payload['description'], '202600001')
        self.assertTrue(payload['returnUrl'].endswith(PayosController._return_url))
        self.assertEqual(payload['signature'], utils.sign_payment_request(
            payload['amount'], payload['cancelUrl'], payload['description'],
            payload['orderCode'], payload['returnUrl'], CHECKSUM_KEY))

    def test_webhook_does_not_open_a_session(self):
        self.assertIs(PayosController.payos_webhook.original_routing['save_session'], False)

    def test_rendering_values_keep_order_code_and_checkout_url(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value={'checkoutUrl': 'https://pay.payos.vn/web/abc'}) as send:
            values = tx._get_specific_rendering_values({})
        self.assertEqual(values, {'api_url': 'https://pay.payos.vn/web/abc'})
        self.assertEqual(tx.provider_reference, str(send.call_args.kwargs['json']['orderCode']))

    def test_redirect_form_posts_to_the_checkout_url(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value={'checkoutUrl': 'https://pay.payos.vn/web/abc'}):
            processing_values = tx._get_processing_values()
        self.assertIn('action="https://pay.payos.vn/web/abc"', processing_values['redirect_form_html'])

    @mute_logger('odoo.addons.payment_vn_payos.models.payment_transaction')
    def test_rendering_values_error_sets_the_transaction_in_error(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, side_effect=ValidationError("boom")):
            values = tx._get_specific_rendering_values({})
        self.assertEqual(values, {})
        self.assertEqual(tx.state, 'error')

    # --- statuses -------------------------------------------------------------

    def test_paid_confirms_the_transaction(self):
        tx = self._create_payos_tx()
        tx._process('payos', self._api_data('PAID'))
        self.assertEqual(tx.state, 'done')

    def test_pending_and_cancelled(self):
        tx = self._create_payos_tx()
        tx._process('payos', self._api_data('PENDING'))
        self.assertEqual(tx.state, 'pending')
        tx._process('payos', self._api_data('EXPIRED'))
        self.assertEqual(tx.state, 'cancel')

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_wrong_amount_paid_is_an_error_not_a_payment(self):
        tx = self._create_payos_tx()
        tx._process('payos', self._api_data('PAID', amountPaid=10000))
        self.assertEqual(tx.state, 'error')

    @mute_logger('odoo.addons.payment.models.payment_transaction',
                 'odoo.addons.payment_vn_payos.models.payment_transaction')
    def test_underpaid_is_an_error(self):
        tx = self._create_payos_tx()
        tx._process('payos', self._api_data('UNDERPAID', amountPaid=5000))
        self.assertEqual(tx.state, 'error')

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_payos_tx()
        tx._set_canceled()
        tx._process('payos', self._api_data('PAID'))
        self.assertEqual(tx.state, 'done')

    # --- webhook --------------------------------------------------------------

    def _post_webhook(self, payload):
        return self.url_open(self._build_url(PayosController._webhook_url), json=payload)

    def test_webhook_confirms_the_transaction(self):
        tx = self._create_payos_tx()
        self.assertEqual(self._post_webhook(self._webhook_payload()).status_code, 200)
        self.assertEqual(tx.state, 'done')

    @mute_logger('odoo.addons.payment_vn_payos.controllers.main')
    def test_webhook_with_a_bad_signature_is_refused(self):
        tx = self._create_payos_tx()
        payload = self._webhook_payload()
        payload['data']['amount'] = 1
        self.assertEqual(self._post_webhook(payload).status_code, 403)
        self.assertEqual(tx.state, 'draft')

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_webhook_short_payment_is_an_error(self):
        tx = self._create_payos_tx()
        self._post_webhook(self._webhook_payload(amount=2000))
        self._post_webhook(self._webhook_payload(amount=2000))
        self.assertEqual(tx.state, 'error')

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_webhook_for_an_unknown_order_code_is_acknowledged(self):
        # PayOS sends a sample payload when the webhook is registered.
        self.assertEqual(self._post_webhook(self._webhook_payload(orderCode=123)).status_code, 200)

    def test_webhook_replay_changes_nothing(self):
        tx = self._create_payos_tx()
        payload = self._webhook_payload()
        self._post_webhook(payload)
        self._post_webhook(payload)
        self.assertEqual(tx.state, 'done')

    # --- return from checkout -------------------------------------------------

    def test_return_asks_payos_and_redirects_to_status(self):
        tx = self._create_payos_tx()
        with patch(SEND, return_value=self._api_data('PAID')):
            response = self.url_open(
                self._build_url(PayosController._return_url),
                params={'code': '00', 'cancel': 'false', 'status': 'PAID', 'orderCode': self.order_code})
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(tx.state, 'done')

    def test_webhook_with_a_body_that_is_not_json_is_a_400_not_an_error(self):
        for body in ('not json', b'\xff\xfe'):
            response = self.url_open(self._build_url(PayosController._webhook_url), data=body,
                                     headers={'Content-Type': 'application/json'})
            self.assertEqual(response.status_code, 400, body)

    def test_return_does_not_trust_its_query_string(self):
        tx = self._create_payos_tx()
        with patch(SEND, return_value=self._api_data('PENDING')):
            self.url_open(
                self._build_url(PayosController._return_url),
                params={'status': 'PAID', 'orderCode': self.order_code})
        self.assertEqual(tx.state, 'pending')

    @mute_logger('odoo.addons.payment_vn_payos.controllers.main')
    def test_return_survives_payos_being_down(self):
        self._create_payos_tx()
        with patch(SEND, side_effect=ValidationError("down")):
            response = self.url_open(
                self._build_url(PayosController._return_url), params={'orderCode': self.order_code})
        self.assertTrue(response.url.endswith('/payment/status'))

    def _sync_with_answer(self, key=CHECKSUM_KEY, signature=None, reference='sync'):
        """`_payos_sync` with PayOS's HTTP answer to GET /v2/payment-requests/{id} (a paid link signed with `key`)."""
        tx = self._create_payos_tx(reference=reference)
        data = {**self._api_data('PAID'), 'id': 'link-1', 'amountRemaining': 0, 'createdAt': '2026-12-21T10:00:00',
                'transactions': [{'reference': 'FT1', 'amount': int(self.amount), 'counterAccountName': None}]}
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps({
            'code': '00', 'desc': 'success', 'data': data,
            'signature': utils.sign_webhook_data(data, key) if signature is None else signature}).encode()
        with patch(REQUEST, return_value=response):
            tx._payos_sync()
        return tx

    def test_sync_believes_an_answer_signed_with_the_checksum_key(self):
        self.assertEqual(self._sync_with_answer().state, 'done')

    def test_sync_refuses_an_answer_without_a_valid_signature(self):
        for key, signature in (('wrong', None), (CHECKSUM_KEY, '')):  # another key, no signature
            with self.subTest(key=key, signature=signature), \
                    self.assertRaisesRegex(ValidationError, 'invalid signature'):
                self._sync_with_answer(key, signature, reference=f'sync-{key}-{signature}')
        self.assertFalse(self.env['payment.transaction'].search([
            ('provider_id', '=', self.payos.id), ('state', '=', 'done')]))

    # --- cron -----------------------------------------------------------------

    def test_cron_syncs_old_pending_transactions_and_survives_failures(self):
        old, young, broken = (self._create_payos_tx(reference=ref) for ref in ('old', 'young', 'broken'))
        old.provider_reference, broken.provider_reference = '1', '2'
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id IN %s",
            (Datetime.subtract(Datetime.now(), minutes=10), (old.id, broken.id)))
        self.env.invalidate_all()

        def send(self_, method, endpoint, **kwargs):
            if endpoint.endswith('/2'):
                raise ValidationError("down")
            return {'orderCode': 1, 'amount': 20000, 'amountPaid': 20000, 'status': 'PAID'}

        with patch(SEND, autospec=True, side_effect=send), \
                mute_logger('odoo.addons.payment_vn_payos.models.payment_transaction'):
            self.env['payment.transaction']._cron_payos_sync_pending()
        self.assertEqual(old.state, 'done')
        self.assertEqual(broken.state, 'draft')
        self.assertEqual(young.state, 'draft')

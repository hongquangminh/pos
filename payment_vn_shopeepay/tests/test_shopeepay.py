import json
from unittest.mock import patch

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_vn_shopeepay import const, utils
from odoo.addons.payment_vn_shopeepay.controllers.main import ShopeepayController
from odoo.addons.payment_vn_shopeepay.tests.common import CLIENT_ID, SECRET_KEY, ShopeepayCommon
from odoo.exceptions import ValidationError
from odoo.fields import Datetime
from odoo.tests import tagged
from odoo.tools import mute_logger

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
PAYMENT_TX = 'odoo.addons.payment.models.payment_transaction'
SHOPEEPAY_TX = 'odoo.addons.payment_vn_shopeepay.models.payment_transaction'
SHOPEEPAY_CTRL = 'odoo.addons.payment_vn_shopeepay.controllers.main'


@tagged('post_install', '-at_install')
class ShopeepayTest(ShopeepayCommon, PaymentHttpCommon):

    # --- provider -------------------------------------------------------------

    def test_only_vnd_is_supported(self):
        self.assertEqual(self.shopeepay._get_supported_currencies().mapped('name'), ['VND'])

    def test_compatible_with_a_vnd_checkout_only(self):
        for currency, expected in ((self.currency, True), (self.currency_euro, False)):
            providers = self.env['payment.provider']._get_compatible_providers(
                self.company_id, self.partner.id, self.amount, currency_id=currency.id)
            self.assertEqual(self.shopeepay in providers, expected, currency.name)

    def test_url_follows_the_provider_state_unless_overridden(self):
        self.shopeepay.state = 'test'
        self.assertEqual(self.shopeepay._build_request_url('/v1/checkout'), const.SANDBOX_API_URL + '/v1/checkout')
        self.shopeepay.state = 'enabled'
        self.assertEqual(
            self.shopeepay._build_request_url('/v1/checkout'), const.PRODUCTION_API_URL + '/v1/checkout')
        self.shopeepay.shopeepay_api_url = 'https://example.test/'
        self.assertEqual(self.shopeepay._build_request_url('/v1/checkout'), 'https://example.test/v1/checkout')

    def test_headers_sign_the_exact_body(self):
        headers = self.shopeepay._build_request_headers('POST', '/v1/checkout', '{"a":1}')
        self.assertEqual(headers['X-Airpay-ClientId'], CLIENT_ID)
        self.assertEqual(headers['X-Airpay-Req-H'], utils.sign('{"a":1}', SECRET_KEY))
        # A GET has no body: signed on the empty string.
        headers = self.shopeepay._build_request_headers('GET', '/v1/checkout/1', None)
        self.assertEqual(headers['X-Airpay-Req-H'], utils.sign('', SECRET_KEY))

    def test_the_signature_covers_the_body_that_is_really_sent(self):
        # `_send_api_request` hands `data=` to the header hook as the payload: sign it, send it unchanged.
        body = '{"reference_id":"S1","amount":2000000}'
        with patch('odoo.addons.payment.models.payment_provider.requests.request') as request:
            request.return_value.json.return_value = {'checkout_id': 'C1'}
            self.shopeepay._send_api_request('POST', '/v1/checkout', data=body)
        kwargs = request.call_args.kwargs
        self.assertEqual(kwargs['data'], body)
        self.assertEqual(kwargs['headers']['X-Airpay-Req-H'], utils.sign(body, SECRET_KEY))

    # --- payment request ------------------------------------------------------

    def test_rendering_values_create_a_checkout_session(self):
        tx = self._create_transaction('redirect', reference='INV/2026/00001')
        answer = {'checkout_id': 'CHK-9', 'checkout_url': 'https://pay.example/chk9', 'reference_id': tx.reference}
        with patch(SEND, return_value=answer) as send:
            values = tx._get_specific_rendering_values({})
        self.assertEqual(values, {'api_url': 'https://pay.example/chk9'})
        self.assertEqual(tx.provider_reference, 'CHK-9')
        self.assertEqual(send.call_args.args[:2], ('POST', '/v1/checkout'))
        # The body is a string: what is signed is what is sent.
        payload = json.loads(send.call_args.kwargs['data'])
        self.assertEqual(payload['reference_id'], 'INV/2026/00001')
        self.assertEqual(payload['amount'], 2000000)  # dong x100
        self.assertEqual((payload['currency'], payload['merchant_ext_id'], payload['store_ext_id']),
                         ('VND', 'M1', 'S1'))
        self.assertIn(ShopeepayController._return_url, payload['return_url'])
        self.assertIn('reference_id=INV%2F2026%2F00001', payload['return_url'])

    @mute_logger(PAYMENT_TX)
    def test_a_refused_request_is_an_error(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, side_effect=ValidationError("409 duplicate_reference_id")):
            self.assertEqual(tx._get_specific_rendering_values({}), {})
        self.assertEqual(tx.state, 'error')

    def test_redirect_form_goes_to_the_checkout_page(self):
        tx = self._create_transaction('redirect')
        answer = {'checkout_id': 'CHK-9', 'checkout_url': 'https://pay.example/chk9'}
        with patch(SEND, return_value=answer):
            html = tx._get_processing_values()['redirect_form_html']
        self.assertIn('action="https://pay.example/chk9"', html)

    # --- return from checkout -------------------------------------------------

    def _open(self, url, params=None, **kwargs):
        return self.url_open(self._build_url(url), params=params, **kwargs)

    def test_return_asks_shopeepay_and_confirms(self):
        tx = self._create_shopeepay_tx()
        with patch(SEND, return_value=self._checkout()) as send:
            response = self._open(ShopeepayController._return_url, {'reference_id': tx.reference})
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(send.call_args.args[:2], ('GET', f'/v1/checkout/{self.checkout_id}'))
        self.assertEqual(tx.state, 'done')

    def test_return_is_never_proof_of_payment(self):
        tx = self._create_shopeepay_tx()
        with patch(SEND, return_value=self._checkout(status='Active')):
            self._open(ShopeepayController._return_url, {'reference_id': tx.reference, 'status': 'successful'})
        self.assertEqual(tx.state, 'pending')

    @mute_logger(SHOPEEPAY_CTRL, SHOPEEPAY_TX)
    def test_return_survives_an_unreachable_shopeepay(self):
        tx = self._create_shopeepay_tx()
        with patch(SEND, side_effect=ValidationError("down")):
            response = self._open(ShopeepayController._return_url, {'reference_id': tx.reference})
        self.assertTrue(response.url.endswith('/payment/status'))
        self.assertEqual(tx.state, 'draft')

    # --- status mapping -------------------------------------------------------

    def test_statuses(self):
        for status, expected in (
            ('Active', 'pending'), ('Successful', 'done'), ('Settled', 'done'),
            ('Expired', 'cancel'), ('Cancelled', 'cancel'), ('successful', 'done'),
        ):
            tx = self._create_shopeepay_tx(reference=f'tx-{status}')
            tx._process('shopeepay', self._checkout(status=status, reference_id=tx.reference))
            self.assertEqual(tx.state, expected, status)

    @mute_logger(PAYMENT_TX, SHOPEEPAY_TX)
    def test_an_unknown_status_is_an_error(self):
        tx = self._create_shopeepay_tx()
        tx._process('shopeepay', self._checkout(status='Weird', reference_id=tx.reference))
        self.assertEqual(tx.state, 'error')

    def test_payment_after_cancel_still_counts(self):
        tx = self._create_shopeepay_tx()
        tx._set_canceled()
        tx._process('shopeepay', self._checkout(reference_id=tx.reference))
        self.assertEqual(tx.state, 'done')

    # --- callback -------------------------------------------------------------

    def _callback(self, payload, check=None, status_code=200):
        with patch(SEND, return_value=check or self._checkout()) as send:
            response = self.url_open(self._build_url(ShopeepayController._webhook_url), json=payload)
        self.assertEqual(response.status_code, status_code)
        return response.json(), send

    def test_callback_confirms_through_a_status_check(self):
        tx = self._create_shopeepay_tx()
        body, send = self._callback({'event': 'checkout.successful', 'checkout_id': self.checkout_id})
        self.assertEqual(body['errcode'], 0)
        self.assertEqual(send.call_args.args[:2], ('GET', f'/v1/checkout/{self.checkout_id}'))
        self.assertEqual(tx.state, 'done')

    def test_callback_finds_the_transaction_by_reference_or_nested_data(self):
        tx = self._create_shopeepay_tx()
        self._callback({'data': {'reference_id': tx.reference}})
        self.assertEqual(tx.state, 'done')

    def test_a_forged_callback_cannot_confirm_a_payment(self):
        tx = self._create_shopeepay_tx()
        self._callback({'checkout_id': self.checkout_id, 'status': 'successful'}, check=self._checkout('Active'))
        self.assertEqual(tx.state, 'pending')

    @mute_logger(SHOPEEPAY_CTRL, SHOPEEPAY_TX)
    def test_callback_while_shopeepay_is_unreachable_asks_for_a_resend(self):
        tx = self._create_shopeepay_tx()
        with patch(SEND, side_effect=ValidationError("down")):
            response = self.url_open(
                self._build_url(ShopeepayController._webhook_url), json={'checkout_id': self.checkout_id})
        self.assertNotEqual(response.json()['errcode'], 0)
        self.assertEqual(tx.state, 'draft')

    @mute_logger(PAYMENT_TX)
    def test_callback_for_an_unknown_checkout_is_acknowledged_and_garbage_refused(self):
        body, send = self._callback({'checkout_id': 'nope'})
        self.assertEqual(body['errcode'], 0)
        send.assert_not_called()
        response = self.url_open(self._build_url(ShopeepayController._webhook_url), data='not json')
        self.assertEqual(response.status_code, 400)

    def test_routes_do_not_open_a_session(self):
        for route in (ShopeepayController.shopeepay_return_from_checkout, ShopeepayController.shopeepay_webhook):
            self.assertIs(route.original_routing['save_session'], False)

    # --- cron -----------------------------------------------------------------

    def _age(self, txs, minutes):
        self.env.cr.execute(
            "UPDATE payment_transaction SET create_date = %s WHERE id IN %s",
            (Datetime.subtract(Datetime.now(), minutes=minutes), tuple(txs.ids)))
        self.env.invalidate_all()

    def test_cron_syncs_and_survives_failures(self):
        paid, young, broken, expired = (
            self._create_shopeepay_tx(reference=ref) for ref in ('paid', 'young', 'broken', 'expired'))
        paid.provider_reference, broken.provider_reference, expired.provider_reference = 'P', 'B', 'E'
        self._age(paid | broken | expired, 10)

        def send(self_, method, endpoint, **kwargs):
            checkout = endpoint.rsplit('/', 1)[1]
            if checkout == 'B':
                raise ValidationError("down")
            return self._checkout(status='Expired' if checkout == 'E' else 'Successful')

        with patch(SEND, autospec=True, side_effect=send), mute_logger(SHOPEEPAY_TX):
            self.env['payment.transaction']._cron_shopeepay_sync_pending()
        self.assertEqual(paid.state, 'done')
        self.assertEqual(broken.state, 'draft')
        self.assertEqual(young.state, 'draft')
        self.assertEqual(expired.state, 'cancel')

import json
from urllib.parse import quote

# Browser tours of the POS QR flow (static/tests/tours/vn_qr_tour.js), run once per adapter. The tours are the same:
# the QR dialog, the customer display, cancel and retry, refund. What differs is the gateway, so an adapter's test
# subclasses `VnQrTours` and says three things:
#   - `_account_values()`: the credentials of its `vn.payment.account`;
#   - `_gateway()`: patch the provider's HTTP calls. It answers "unpaid" until `self.paid` (VND) is set, and then only
#     for the intents from number `self.paid_from` on (1 = the first one created), registered with `self._issue(ref)`;
#   - `_webhook()`: the callback the provider would send for the first intent, signed with the adapter's own code.
# A plain mixin (not a TestCase) so that the loader does not run it on its own; the adapter's class carries the tags.


class VnQrTours:
    allow_inherited_tests_method = True  # the loader only collects the tests defined in the class itself otherwise
    provider = None
    TXN_ID = 'TXN-TOUR'
    # What the cashier sees when the refund line is paid: `done` (gateway confirms), `pending` (gateway confirms
    # later), `manual` (no refund API). The Python side checks the refund record against `refund_states`.
    refund_outcome = 'manual'
    refund_states = ['manual']  # the cashier's confirmation is recorded
    # Cancelling asks the provider (and finds the money when the customer paid at the same moment): PayOS and the
    # static QR of SePay/Casso. The other gateways cannot cancel, so the QR is simply closed.
    cancel_finds_payment = True

    @classmethod
    def _account_values(cls):
        raise NotImplementedError

    def _gateway(self):
        raise NotImplementedError

    def _webhook(self):
        raise NotImplementedError

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        vnd = cls.env.ref('base.VND')
        vnd.active = True
        cls.account = cls.env['vn.payment.account'].create({
            'name': 'Tour store', 'provider': cls.provider, **cls._account_values(),
        })
        method = cls.env['pos.payment.method'].create({
            'name': 'QR Pay', 'payment_provider': 'vn_qr', 'payment_method_type': 'external_qr', 'type': 'bank',
            'journal_id': cls.env['account.journal'].create({'name': 'VN Bank', 'type': 'bank', 'code': 'VNQB'}).id,
            'vn_payment_account_id': cls.account.id,
        })
        cls.main_pos_config.write({'payment_method_ids': [(4, method.id)]})
        # The shop is in dong while the test company is not: no pricelist, so core does not compare currencies.
        cls.main_pos_config.use_pricelist = False
        cls.main_pos_config.currency_id = vnd
        cls.env['product.template'].create({
            'name': 'QR Coffee', 'available_in_pos': True, 'list_price': 2000, 'taxes_id': False,
        })

    def setUp(self):
        super().setUp()
        self.paid = 0
        self.paid_from = 1
        self.cancel_refused = False  # PayOS only: its cancel call answers an error when the customer already paid
        self.refs = []
        self._gateway()

    # ---- what the adapters' fake gateways share -------------------------------

    def _issue(self, ref):
        """Register the reference of a payment the gateway has been asked to create, and return it."""
        self.refs.append(ref)
        return ref

    def _paid_amount(self, ref):
        """What the customer paid for `ref`: the amount from the intent `paid_from` on, else nothing."""
        return self.paid if ref in self.refs and self.refs.index(ref) + 1 >= self.paid_from else 0

    def _json_webhook(self, path, body, headers=None):
        return {
            'path': path, 'method': 'POST', 'body': json.dumps(body),
            'headers': {'Content-Type': 'application/json', **(headers or {})},
        }

    # ---- helpers --------------------------------------------------------------

    def _tour(self, name, **kwargs):
        self.start_pos_tour(name, **kwargs)

    def _intents(self):
        return self.env['vn.payment.intent'].search([('account_id', '=', self.account.id)], order='id')

    # ---- the tours ------------------------------------------------------------

    def test_paid_by_webhook(self):
        spec = quote(json.dumps(self._webhook()), safe='')  # the tour posts it (cookie: no `;` or space allowed)
        self._tour('vn_qr_paid_by_webhook', cookies={'vn_webhook': spec})
        intent = self._intents()
        self.assertEqual((intent.state, intent.provider_txn_id, intent.paid_amount), ('paid', self.TXN_ID, 2000))
        self.assertEqual(self.env['pos.order'].search_count([('amount_total', '=', 2000)]), 1)

    def test_check_status_button(self):
        self.paid = 2000
        self._tour('vn_qr_check_status')
        self.assertEqual(self._intents().mapped('state'), ['paid'])

    def test_cancel_and_retry(self):
        self.paid, self.paid_from = 2000, 3  # only the third QR is paid
        self._tour('vn_qr_cancel_and_retry')
        # The cancel button and the close button each closed their own QR; the third one was paid.
        self.assertEqual(self._intents().mapped('state'), ['cancelled', 'cancelled', 'paid'])

    def test_cancel_after_customer_paid(self):
        if not self.cancel_finds_payment:
            self.skipTest("This gateway cannot cancel a payment: cancelling only closes the QR.")
        self.paid, self.cancel_refused = 2000, True
        self._tour('vn_qr_cancel_after_customer_paid')
        self.assertEqual(self._intents().mapped('state'), ['paid'])

    def test_amount_mismatch_is_shown_to_the_cashier(self):
        self.paid = 1500
        self._tour('vn_qr_amount_mismatch')
        intent = self._intents()
        self.assertEqual((intent.state, intent.paid_amount), ('mismatch', 1500))

    def test_refund(self):
        self.paid = 2000
        self._tour(f'vn_qr_refund_{self.refund_outcome}')
        refunds = self.env['vn.payment.refund'].search([('account_id', '=', self.account.id)])
        self.assertEqual(refunds.mapped('state'), self.refund_states)
        self.assertEqual(self.env['pos.order'].search_count([('amount_total', '=', -2000)]), 1)

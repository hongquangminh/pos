# Changelog

## 19.0.1.5.4

### Security
- **Refunds are compared with the refund order.** `pos_refund` runs before the POS syncs the refund order, so it cannot require one. A new hourly cron (*Vietnam QR Payment: compare refunds with refund orders*) compares each refund, 6 hours after it was made (time for an offline POS to sync), with the refund order that holds it. A refund that no refund order holds, whose refund order shows another amount, or that refunds an order other than the one the QR payment paid is flagged *Needs review* (new filter and columns in *VN QR Refunds*), noted on the original order, and given as a to-do on the POS session to each POS manager of the company. A refund order synced later clears the flag. Refused refunds are not reviewed.
- New fields on `vn.payment.refund`: `session_id` (the open session when the refund was made), `review_checked`, `review_needed`, `review_note`.
No data migration: refunds of the last 30 days are reviewed at the first run.

## 19.0.1.5.3

### Security
- **A QR payment only pays a line of its own payment method.** Order validation (`pos.order._check_vn_qr_payments`) also requires the intent's payment method to be the one of the payment line. Before, on a Point of Sale with two Vietnam QR methods (two receiving accounts), a tampered client could validate a line of method B with a transfer received on the account of method A, and the session booked that money on the wrong journal. The POS client always sends the method of the line, so nothing changes for a cashier.
No data migration.

## 19.0.1.5.2

### Fixed
- `pos_refund_manual`: reject a missing refund id with a clear message instead of an access error.
### Added
- Vietnamese translations for POS QR refund UI, crons and gateway messages.

## 19.0.1.5.1

### Fixed
- **A gateway that does not answer is no longer reported as a refusal.** An HTTP 5xx from a provider (VNPay, MoMo, ZaloPay, PayOS), or an answer that is not a JSON object, now counts like a timeout: the call may have reached the provider, so a refund stays `pending` (check the provider's portal) instead of `failed`. Before, a 5xx with a JSON body read as a refusal and the POS asked the cashier to transfer the money by hand, which could pay the customer twice. New `_vn_request()` helper (used by `_vn_http_json()` and by the SePay and Casso adapters) and `VnProviderDown`, a `UserError` subclass.
- **The cashier sees a short sentence, not a library error.** "PayOS is not reachable right now (no answer within 10 s)." replaces the `HTTPSConnectionPool(host=..., port=443): Max retries exceeded ...` text in the POS alert; the detail goes to the log. The same sentence reaches *Check payment status* and the *Check Connection* verdict.
- The polling cron asks a provider that did not answer once per run instead of once per pending intent. With 10 s per call (30 s for MoMo) and several open QR payments, one outage used to keep the cron worker busy until Odoo killed it. A pending intent still expires on time. The refund cron logs a provider outage as a warning instead of an error with a traceback.
- SePay and Casso: an answer that is valid JSON but not an object no longer raises `AttributeError`.
No data migration.

## 19.0.1.5.0

### Changed
- A refund the cashier transfers by hand (PayOS, SePay, Casso have no refund API) now leaves a trace in Odoo. Before, the POS asked the cashier to transfer and confirm, and nothing was recorded: *VN QR Refunds* stayed empty and the original order had no note. After the cashier confirms, a `done by hand` row is written (new RPC `pos_refund_record_manual`, same arguments as `pos_refund`; retrying the same refund line finds the row, and the amount counts against the paid QR payment of the original order) and a note with who and how much is posted on the original order. The same note is now posted when the cashier confirms a transfer after a gateway refused a refund (VNPay, MoMo, ZaloPay). When no paid QR payment of the original order has the amount left, nothing is recorded, as before.
- *QR Payments* report: new column *Refunded amount*.
- The Odoo Apps page said that refunds are always manual and that the cashier records a reason; corrected (the POS records the confirmation, and VNPay, MoMo and ZaloPay refund through the gateway). No data migration.

## 19.0.1.4.2

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.4.1

### Changed
- The browser tours of the QR flow (`static/tests/tours/vn_qr_tour.js`) moved here from `pos_payment_vn_payos`, so every adapter runs them against its own gateway. New tours: a refund of a QR payment from the Orders screen, with the three outcomes the cashier can meet (the gateway confirms, the gateway confirms later, no refund API so the cashier transfers by hand). `tests/common.py` is the shared base of the adapters' tour tests. Test bundle and test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.4.0

### Added
- **Check Connection** button on the receiving account form (administrators only). It tests the account without a payment and keeps the verdict on the form (`check_result`, `check_date`): whether the webhook URL is a public HTTPS address the provider can call, and, through the adapter's `_vn_check_credentials()` hook, whether the provider accepts the credentials. Adapters older than their matching release report that there is no check. No data migration.

## 19.0.1.3.6

### Security
- A payment method of a receiving account restricted to users (*Restricted to Users*) can now be archived, unarchived or deleted only by those users and by Administrators. Before, any POS manager could archive or delete the QR method of another store of the same company, and that counter lost its QR payment. An account without a user list behaves as before.

## 19.0.1.3.5

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.3.4

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.3.3

### Security
- A receiving account restricted to users (*Restricted to Users*) can now be put on a payment method, or taken off one, only by those users and by Administrators. Before, any POS manager could set it on a method of their own company, or repoint a method of that store to another account (record rules do not guard a many2one value, and POS managers can edit every payment method of the company), which could send a store's QR payments to the wrong bank account. An account without a user list behaves as before.

## 19.0.1.3.2

### Security
- A QR payment method must now use a receiving account of its own company. Before, the *VN QR Quick Setup* wizard (an Administrator picking an account of another company, or changing the company after picking the account) and the payment method form (a POS manager) accepted it, and the POS then took the payments of one company into the bank account of the other. The wizard also checks that the chosen account, Point of Sale and bank journal belong to its company. Existing methods are not touched; the check applies when a method or the wizard is saved.

### Tests
- The quick setup wizard is covered for access (only Administrators get the menu and can run it, nobody else can run an Administrator's wizard record), for companies (an Administrator cannot set up a company they are not in) and for restricted accounts (adding a restricted account to another Point of Sale keeps its user list: a cashier off the list still gets an access error).

## 19.0.1.3.1

### Fixed
- *VN QR Quick Setup*: a new Point of Sale created by the wizard no longer receives the QR payment methods of the other stores. Odoo gives a new Point of Sale every non-cash payment method of the company by default, so it also got the *Vietnam QR* methods (and receiving accounts) of every other store. It now has only the method set up by the wizard. A Point of Sale that already existed is not touched.

## 19.0.1.3.0

### Added
- A QR payment method created with a receiving account now gets the logo of its provider as its image, so the POS payment screen shows it in place of the generic card icon. It uses the standard `image` field of the payment method (nothing to patch in the POS): a method that already has an image keeps it, and the image can be replaced or removed on the method. Existing methods without an image receive the logo when this app is updated.
- Payment method images are kept up to 128x128 px instead of 50x50 (the POS shows them at 50 px; the larger size keeps them sharp on high-density screens).
- A POS manager can now change the image of a payment method while a session is open (core blocked it with every other edit); the POS shows the new image after a reload.
- `vn.payment.account._vn_logo()`: returns the logo an adapter ships at `pos_payment_vn_<provider>/static/img/logo.png`. A third-party adapter can ship the file or override the method.

## 19.0.1.2.0

### Added
- *Point of Sale > Configuration > VN QR Quick Setup* (Administrators): one screen that sets up a store. Pick the provider, name the store, and it creates the receiving account, a *Vietnam QR* payment method on a bank journal (outstanding account filled in, as the form does) and adds the method to a new or an existing Point of Sale; then it opens the new account so the provider keys can be entered. Choosing an existing account adds it (and its payment method) to another Point of Sale. Works for every adapter without changes: the keys stay on the account form. A Point of Sale with an open session is refused by Odoo and nothing is created.

## 19.0.1.1.7

### Changed
- The POS asks for the state of a QR payment every 3 seconds during the first minute, then every 10 seconds (it was every 3 seconds for up to 20 minutes). The bus message stays the fast path; the poll is the safety net for a lost message. Requests no longer overlap when the server is slow.
- A refund through the gateway writes a note on the original POS order: who refunded, how much, through which payment method, for which refund order and the outcome. The original order comes from the browser (`origin_order_ids`), so this leaves a trace on it for the person who looks at the order afterwards.

## 19.0.1.1.6

### Security
- QR refunds are now limited to the companies of the user (record rule), like receiving accounts and QR payments since 19.0.1.1.1: a POS manager of one company no longer reads the refunds of another company in *VN QR Refunds*.

### Fixed
- Asking a new QR for a line whose amount changed no longer creates a second payment when cancelling the first QR shows that the customer has just paid it: the cashier gets "already paid by QR for a different amount" instead of a second QR.

## 19.0.1.1.5

### Security
- New field *Restricted to Users* on the receiving account, for several stores in one company. When it is filled, only those users and Administrators see the account, its QR payments and its refunds (three record rules), and the `pos_*` calls that create, read, check, cancel or refund a QR payment on it refuse everyone else with an access error. Before, any POS user of the company could do this on every store's account. Empty list keeps the old behaviour: nothing changes on upgrade.

## 19.0.1.1.4

### Added
- `pos_payment_vn_base.vietqr` (static VietQR payload, payment code, memo matching) and `vn.payment.account._vn_static_qr()`, shared by the SePay and Casso adapters instead of two copies. No change in behaviour, stored QR payloads and payment codes.

## 19.0.1.1.3

### Changed
- Documentation only: ShopeePay is no longer listed among the adapters (its modules moved to the `19.0-shopeepay` branch).

## 19.0.1.1.2

### Fixed
- The polling cron commits after each intent. Before, it held the row locks of every intent it had already asked about until the whole run ended, so a slow provider made webhooks and the cashier's Check / Cancel buttons wait on those rows.

### Changed
- Only `pos_create` sends the QR image (`qr_image`); `pos_get_state`, `pos_check` and `pos_cancel` no longer redraw it every 3 seconds. `intent._pos_payload(with_qr=True)` asks for it.
- New helper `account._vn_walk_once(since, walk)` for adapters that look a payment up in a list of transfers: during the polling cron the list is fetched once per account instead of once per pending QR, and a provider failure is not retried for each of them.

## 19.0.1.1.1

### Security
- Receiving accounts and QR payments are now limited to the companies of the user (two record rules): a POS manager of one company no longer reads the QR takings and account names of another company.

### Fixed
- A second transfer that arrives after the first one was found by the status query (so no transaction id was stored) is now recorded as an extra transfer for a person to look at, instead of being dropped.
- A webhook body that is valid JSON but not an object (`[]`) is answered with 400 instead of a 500 with a traceback.
- New helper `_known_provider_ref` for adapters that read the payment code from a bank memo.

## 19.0.1.1.0

### Added
- Refunds through the provider. A negative payment line on a Vietnam QR method now asks the provider to send the money back when its adapter supports it (new hooks `_refund_supported`, `_refund_payment`, `_query_refund`, `_refund_new_ref` on `vn.payment.account`); otherwise, or when the provider refuses, the cashier still transfers by hand and confirms.
- New model `vn.payment.refund` (menu *Reporting > VN QR Refunds*): one row per refund, written and committed *before* the provider is called, so a crash or a browser reload can never refund twice (the refund line uuid is idempotent). States: pending, done, failed, done by hand. The *To check* filter lists the refunds that need a person.
- The refund is taken from the paid QR payment of the original order (never more than what is left of it); a cron (every 10 minutes) closes the refunds a provider confirms later, and a refund that fails after the cashier was told it was sent is posted on the POS order.
- Helpers for adapters, so a provider no longer copies them: `account._vn_http_json()` (calls the provider, returns its JSON object, any network or format failure is a `UserError`), `account._vn_base_url()`, `account._vn_new_reference()`, `intent._find_by_ref(account, provider_ref)`, and `VnCustomerPageMixin` for the pages a provider sends the customer's phone back to.

### Changed
- `_verify_webhook` and `_parse_webhook` have a safe default (reject / nothing) instead of raising `NotImplementedError`: an adapter whose provider calls a route of its own no longer has to stub them. No change for a provider that implements them.
- The "is not reachable" message is one translatable string in this module (`Không kết nối được %s: %s`), shared by the adapters that use `_vn_http_json`.

## 19.0.1.0.3

### Fixed
- The polling cron expires a pending QR after 30 minutes even when the provider cannot be reached (a revoked key or an outage no longer keeps it pending forever or logs an `ERROR` traceback every 2 minutes). A failing query is logged as a warning.
- A QR that was just cancelled or expired is checked again 6 hours later, not on the next cron run, which spent provider API quota (Casso allows 2 requests per minute).

## 19.0.1.0.2

### Fixed
- Cancelling a QR payment always closes the payment: if the provider refuses or cannot be reached, the cashier is no longer stuck with the QR dialog open (the provider's status is still checked first, so a transfer that already arrived stays `paid`).
- Pressing Esc on the QR dialog while the connection drops no longer leaves the payment line waiting for 20 minutes.
- A second transfer on the same QR, or money arriving for a cancelled QR after a browser reload, now alerts the cashier. Each mismatch is shown once.
- With several Vietnam QR payment methods on one POS, a terminal only reacts to the bus messages of its own method instead of calling the server for all of them.

## 19.0.1.0.1

### Security
- `pos_create` now checks that the caller can read the POS config before switching to `sudo()`, so a POS user can no longer create or cancel QR payments on a store or company they cannot access.
- Order validation only accepts a paid QR transfer of the same POS config that is not already linked to another payment, and links it to the order. A missing line uuid never matches.

### Fixed
- After a browser reload, cancelling a waiting payment line no longer discards a transfer that was already paid: the line stays and the cashier can complete it.

## 19.0.1.0.0

- First release.

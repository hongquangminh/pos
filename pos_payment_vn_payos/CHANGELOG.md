# Changelog

## 19.0.1.2.5

### Security
- The status query (`GET /v2/payment-requests/{id}`, used by *Check payment status*, cancel and the polling cron) is believed only when its `signature` matches, computed with the checksum key like a webhook's. PayOS's official SDK checks it the same way. An answer without a valid signature is refused (the intent stays pending; the webhook still confirms it).

### Changed
- Tests for the refund review of `pos_payment_vn_base` 19.0.1.5.4.

## 19.0.1.2.4

### Changed
- Tests for the payment-method check of `pos_payment_vn_base` 19.0.1.5.3 (an intent of another QR method of the same POS does not validate the line). Test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.2.3

### Changed
- Tests for a provider that is down (HTTP 5xx, no answer): see `pos_payment_vn_base` 19.0.1.5.1. Test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.2.2

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.2.1

### Changed
- The tour script moved to `pos_payment_vn_base`; the PayOS tour test (`tests/test_payos_tour.py`, was `test_base_tour.py`) now builds on the shared base of the adapters' tour tests and signs its own webhook in Python. New: the refund tour (manual transfer). Test code only, no change to a production page or to the data.

## 19.0.1.2.0

### Added
- **Check Connection** (from `pos_payment_vn_base` 19.0.1.4.0) creates a 2.000 VND test link signed with the checksum key and cancels it at once, so Client ID, API key and checksum key are all tested; no payment is made. Needs `pos_payment_vn_base` >= 19.0.1.4.0.

## 19.0.1.1.3

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.1.2

### Added
- Browser tours (and their `HttpCase` tests) for the POS QR flow of `pos_payment_vn_base`: QR dialog, QR on the customer display, payment by webhook, *Check payment status*, cancel and retry, closing the dialog, a cancel that loses the race to the customer, and an amount mismatch. The provider is mocked, so they run offline. They add nothing to a production page: the tour script is only in the test bundle. No data migration.

## 19.0.1.1.1

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.1.0

### Added
- Ships the PayOS logo (`static/img/logo.png`, the one the PayOS website uses; a trademark of its owner, used here only to identify the integration). With `pos_payment_vn_base` 19.0.1.2.0 or later, the POS payment screen shows it on the PayOS payment methods instead of the generic card icon. No change when the base is older.

## 19.0.1.0.7

### Added
- Demo data (loaded only into a database created with demo data): a "Demo PayOS" receiving account with fake keys, a "PayOS QR (demo)" POS payment method and a "Demo PayOS QR" Point of Sale, so a trial install has something to open. Re-running `-u` never resets what you changed. No data migration; replace the fake keys with your own before taking a payment.

## 19.0.1.0.6

### Fixed
- A call with a signature that is not ASCII text (or a signed field with a lone surrogate, which JSON allows) no longer ends in an HTTP 500 and a traceback in the server log: `hmac.compare_digest` raised `TypeError`. It is refused like any wrong signature.

## 19.0.1.0.5

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.0, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.0.4

### Fixed
- `verify_webhook` returns `False` for a body that is not a JSON object instead of raising.

## 19.0.1.0.3

### Changed
- Calls PayOS through the shared `_vn_http_json` helper of the base module. Same requests and answers; when PayOS refuses without a description the message now shows PayOS's result code instead of the HTTP status.

## 19.0.1.0.2

### Changed
- The bank transfer memo is `POS` + the last 6 digits of the millisecond clock instead of the first 6. The old memo was identical for about 2 h 46 min; the new one repeats only every ~17 minutes, longer than a PayOS link lives, so payments on the bank statement can be told apart.

## 19.0.1.0.1

### Fixed
- Cancelling a payment after the PayOS link expired (15 minutes) now closes it: an `EXPIRED` status is treated like `CANCELLED`, so the cashier can switch to another payment method.

## 19.0.1.0.0

- First release.

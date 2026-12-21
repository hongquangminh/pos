# Changelog

## 19.0.1.3.4

### Security
- **Payment URL** and **VNPay API URL** must be an `https://` address (a constraint on save). Some answers of the gateway carry no signature, so TLS is what authenticates them.

## 19.0.1.3.3

### Changed
- Tests for a provider that is down (HTTP 5xx, no answer): a refund answered with an HTTP 5xx stays `pending` (see `pos_payment_vn_base` 19.0.1.5.1). Test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.3.2

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.3.1

### Added
- Browser tours (with their `HttpCase` tests) for the POS QR flow with VNPay: payment by callback (the signed IPN, the `querydr` call), *Check payment status*, cancel and retry, an amount mismatch, and a refund (the gateway confirms it). The provider's HTTP calls are mocked, so they run offline. Test code only: no change to a production page, to the code or to the data.

## 19.0.1.3.0

### Added
- **Check Connection** (from `pos_payment_vn_base` 19.0.1.4.0) asks VNPay about a payment that does not exist (`querydr`): VNPay refuses a wrong Terminal Code, Hash Secret or Sandbox switch before the first customer does. Needs `pos_payment_vn_base` >= 19.0.1.4.0.

## 19.0.1.2.4

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.2.3

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.2.2

### Changed
- The **Beta** label is dropped from the app name and the store page: a real 2,000 VND payment went through this app on a production terminal. The README and the store page now state what is still unconfirmed (the IPN call from VNPay's servers) and the README lists it under Known issues. No code change.

## 19.0.1.2.1

### Changed
- Field labels carry the provider name (VNPay Sandbox, API URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.2.0

### Added
- Ships the VNPay logo (`static/img/logo.png`, the one the VNPay website uses; a trademark of its owner, used here only to identify the integration). With `pos_payment_vn_base` 19.0.1.2.0 or later, the POS payment screen shows it on the VNPay payment methods instead of the generic card icon. No change when the base is older.

## 19.0.1.1.5

### Added
- Demo data (loaded only into a database created with demo data): a "Demo VNPay" receiving account with fake keys, a "VNPay QR (demo)" POS payment method and a "Demo VNPay QR" Point of Sale, so a trial install has something to open. Re-running `-u` never resets what you changed. No data migration; replace the fake keys with your own before taking a payment.

## 19.0.1.1.4

### Fixed
- A call with a signature that is not ASCII text (or a signed field with a lone surrogate, which JSON allows) no longer ends in an HTTP 500 and a traceback in the server log: `hmac.compare_digest` raised `TypeError`. It is refused like any wrong signature.
- The QR link `/vn_pay/vnpay/pay/<id>/<token>` answers 404 for a token with non-ASCII characters instead of an HTTP 500.

## 19.0.1.1.3

### Changed
- Store page: screenshot of the POS payment method form. No code change.

## 19.0.1.1.2

### Changed
- The app is labelled **Beta** in its name and on its store page until a payment has run against a real account. The website app (`payment_vn_vnpay`) took a real payment, this POS app has only run against mocked VNPay replies.

## 19.0.1.1.1

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.0, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.1.0

### Added
- Refunds through VNPay: a POS refund line sends the VNPay `refund` command (full `02`, partial `03`). Code `00` confirms it; an answer with a bad signature leaves it pending (the money may have left); any other code is a refusal and the cashier can transfer by hand. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

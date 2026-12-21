# Changelog

## 19.0.1.4.4

### Security
- A paid answer of the query API is believed only when it names this payment (`orderId`) and the account's partner code. MoMo documents no signature for the v2 query answer, so it cannot be checked.
- **MoMo API URL** must be an `https://` address (a constraint on save). Some answers of the gateway carry no signature, so TLS is what authenticates them.

## 19.0.1.4.3

### Changed
- Tests for a provider that is down (HTTP 5xx, no answer): see `pos_payment_vn_base` 19.0.1.5.1. Test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.4.2

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.4.1

### Added
- Browser tours (with their `HttpCase` tests) for the POS QR flow with MoMo: payment by callback (the signed IPN, the query call), *Check payment status*, cancel and retry, an amount mismatch, and a refund (the gateway confirms it). The provider's HTTP calls are mocked, so they run offline. Test code only: no change to a production page, to the code or to the data.

## 19.0.1.4.0

### Added
- **Check Connection** (from `pos_payment_vn_base` 19.0.1.4.0) queries an order that does not exist: MoMo refuses a wrong Partner Code, Access Key, Secret Key or Sandbox switch. Needs `pos_payment_vn_base` >= 19.0.1.4.0.

## 19.0.1.3.4

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.3.3

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.3.2

### Changed
- Known issues: a MoMo refund still in progress (`resultCode` 7000 / 7002) stays pending until someone closes it by hand, because the refund query API is not polled yet (issue #131). Documentation only, no code change.

## 19.0.1.3.1

### Changed
- Field labels carry the provider name (MoMo Sandbox, API URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.3.0

### Added
- Ships the MoMo logo (`static/img/logo.png`, the one the MoMo website uses; a trademark of its owner, used here only to identify the integration). With `pos_payment_vn_base` 19.0.1.2.0 or later, the POS payment screen shows it on the MoMo payment methods instead of the generic card icon. No change when the base is older.

## 19.0.1.2.4

### Added
- Demo data (loaded only into a database created with demo data): a "Demo MoMo" receiving account with fake keys, a "MoMo QR (demo)" POS payment method and a "Demo MoMo QR" Point of Sale, so a trial install has something to open. Re-running `-u` never resets what you changed. No data migration; replace the fake keys with your own before taking a payment.

## 19.0.1.2.3

### Fixed
- A call with a signature that is not ASCII text (or a signed field with a lone surrogate, which JSON allows) no longer ends in an HTTP 500 and a traceback in the server log: `hmac.compare_digest` raised `TypeError`. It is refused like any wrong signature.
- A body that is not JSON (or not UTF-8) is answered with HTTP 400 instead of an HTTP 500 and a traceback in the server log. (IPN)

## 19.0.1.2.2

### Changed
- Store page: screenshot of the QR dialog in the Point of Sale (the QR in it is a sample). No code change.

## 19.0.1.2.1

### Changed
- Store page: screenshot of the POS payment method form. No code change.

## 19.0.1.2.0

### Added
- **Payment Type** field on the MoMo account: `captureWallet` (MoMo wallet, default, unchanged), `payWithATM` or `payWithCC`. With a card type the QR is the MoMo web payment page (`payUrl`), which a phone camera opens, so a payment can be tested on the MoMo sandbox with a test card when the MoMo test app is not at hand. The IPN, the return page and the query work the same for every type.

## 19.0.1.1.3

### Fixed
- A payment refused by MoMo with code `1002` (rejected by the card issuer) or `1007` (account missing or inactive) now closes the QR as cancelled, so the cashier can start a new one. Before, the intent stayed `pending` for ever and the QR dialog kept waiting. Found on a first payment against the MoMo sandbox and a live account.

## 19.0.1.1.2

### Changed
- The app is labelled **Beta** in its name and on its store page until a payment has run against a real account. No payment has run against a MoMo account yet: the create and query calls work against the MoMo public sandbox, the IPN and the payment itself are not verified.

## 19.0.1.1.1

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.0, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.1.0

### Added
- Refunds through MoMo: a POS refund line calls `/v2/gateway/api/refund` (full or partial; MoMo accepts at least 1,000 VND). `resultCode` 0 confirms it; 7000 / 7002 keep it pending (check the MoMo portal); anything else is a refusal and the cashier can transfer by hand. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

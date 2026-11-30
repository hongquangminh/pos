# Changelog

## 20.0.1.3.4

### Fixed
- Casso webhook signature: sort keys inside JSON lists as well as objects (same change as `payment_vn_casso`).

## 20.0.1.3.3

### Fixed
- Needs `pos_payment_vn_base` 20.0.1.5.1. An unreachable Casso (no answer, HTTP 5xx) now reads "Casso is not reachable right now (...)" in the POS and in the connection check, and the polling cron asks it once per run. An answer that is valid JSON but not an object no longer raises `AttributeError`. No data migration.

## 20.0.1.3.2

### Fixed
- Banner: it still said "Odoo 19" (copied from the 19.0 release); it now says "Odoo 20".
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 20.0.1.3.1

### Added
- Browser tours (with their `HttpCase` tests) for the POS QR flow with Casso: payment by callback (the payment code in the transfer memo, the signed `X-Casso-Signature` webhook, the transaction query), *Check payment status*, cancel and retry, a cancel that loses the race to the customer, an amount mismatch, and a refund (manual transfer). The provider's HTTP calls are mocked, so they run offline. Test code only: no change to a production page, to the code or to the data.

## 20.0.1.3.0

### Changed
- The **Check API Key** button is now part of the **Check Connection** button of the account (`pos_payment_vn_base` 19.0.1.4.0): same call, and it also reports an empty webhook secret key and a missing API key. Needs `pos_payment_vn_base` >= 19.0.1.4.0.

## 20.0.1.2.3

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 20.0.1.2.2

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 20.0.1.2.1

### Changed
- Ported to Odoo 20.0.

## 19.0.1.2.1

### Changed
- Field labels carry the provider name (Casso Bank, Account Number, Payment Code Prefix), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.2.0

### Added
- Ships the Casso logo (`static/img/logo.png`, the one the Casso website uses; a trademark of its owner, used here only to identify the integration). With `pos_payment_vn_base` 19.0.1.2.0 or later, the POS payment screen shows it on the Casso payment methods instead of the generic card icon. No change when the base is older.

## 19.0.1.1.6

### Added
- Demo data (loaded only into a database created with demo data): a "Demo Casso" receiving account with fake keys, a "Casso QR (demo)" POS payment method and a "Demo Casso QR" Point of Sale, so a trial install has something to open. Re-running `-u` never resets what you changed. No data migration; replace the fake keys with your own before taking a payment.

## 19.0.1.1.5

### Fixed
- A webhook signed over a field with a lone surrogate (JSON allows it) no longer ends in an HTTP 500 and a traceback in the server log: it is refused like any wrong signature.

## 19.0.1.1.4

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.4, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.1.3

### Changed
- The VietQR and payment-code helpers now come from `pos_payment_vn_base` 19.0.1.1.4 (update both apps together); Casso's own `utils.py` keeps only the webhook signature. No change in behaviour, no data migration.

## 19.0.1.1.2

### Fixed
- The polling cron reads the Casso transaction list once per account for all its pending QRs, not once per QR (Casso allows 2 requests a minute), and does not call again after Casso refused. Needs `pos_payment_vn_base` 19.0.1.1.2.

## 19.0.1.1.1

### Fixed
- The payment code is read from the right place in the memo: a bank tag that looks like the code prefix (prefix `MB`, memo `MBVCB.7712345678.MBK7Q2M9XW`) no longer hides the real code. `utils.find_code` is now `find_codes` and returns every candidate; the webhook keeps the one that belongs to a payment of the account.

## 19.0.1.1.0

### Changed
- The bank is now picked from the banks of the free **Vietnam Bank List** app (`l10n_vn_bank_list`, new dependency) instead of a built-in list of 44 banks. One list to maintain; banks added there become available here.
- The bank must have a 6-digit NAPAS BIN as its BIC.

### Migration
- Existing records are converted automatically on update: the stored BIN is matched to the bank of the same BIC. A bank deleted from the list is recreated, so no QR loses its bank.

## 19.0.1.0.2

### Fixed
- The Casso account form requires the webhook secret, so an account can no longer be saved without it and then reject every Casso webhook at the counter.

## 19.0.1.0.1

### Fixed
- Cancelling a QR whose transfer already arrived looks up Casso once instead of twice (up to 5 API requests instead of 10, within Casso's rate limit).

## 19.0.1.0.0

- First release.

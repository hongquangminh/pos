# Changelog

## 19.0.1.0.12

### Security
- The status query (`GET /v2/payment-requests/{id}`, used by the return page and the cron) is believed only when its `signature` matches, computed with the checksum key like a webhook's. PayOS's official SDK checks it the same way. An answer without a valid signature raises (the transaction stays as it was; the webhook still confirms it).

## 19.0.1.0.11

### Changed
- Browser tour of the website checkout (`static/tests/tours/vn_checkout_tour.js`, the same file in every website provider): add to cart, checkout, payment form, redirect to the gateway, callbacks and return page, confirmation page, three scenarios against a mocked gateway. Test bundle and test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.0.10

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.0.9

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.0.8

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.0.7

### Changed
- Field labels carry the provider name (PayOS API Key), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.0.6

### Fixed
- A call with a signature that is not ASCII text (or a signed field with a lone surrogate, which JSON allows) no longer ends in an HTTP 500 and a traceback in the server log: `hmac.compare_digest` raised `TypeError`. It is refused like any wrong signature.
- A body that is not JSON (or not UTF-8) is answered with HTTP 400 instead of an HTTP 500 and a traceback in the server log. (webhook)

## 19.0.1.0.5

### Changed
- Code tidy-up, no change in behaviour: the unused `_logger` is removed from `models/payment_provider.py`.

## 19.0.1.0.4

### Fixed
- `utils.verify_webhook` answers `False` for a payload that is not a JSON object, like the POS copy (the controller already refused it, so no behaviour change on the webhook).

## 19.0.1.0.3

### Security
- Two webhooks (or two payment results) with a wrong amount can no longer confirm an order: the amount is checked again when the transaction is already in `error`.

## 19.0.1.0.2

### Changed
- The payment method is now labelled "VietQR (PayOS)" so customers can tell it apart from the other Vietnamese VietQR provider when both are enabled at checkout. Existing databases are renamed on update only if the label is still the old "VietQR"; a label you set yourself is kept (Payment Methods > edit the name).

## 19.0.1.0.1

### Fixed
- The payment amount sent to PayOS is rounded to the nearest dong instead of truncated.
- The webhook route no longer creates a session for every call (`save_session=False`, like the return route).

## 19.0.1.0.0

- First release.

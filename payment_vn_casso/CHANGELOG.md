# Changelog

## 19.0.1.0.13

### Security
- The *Check API key* button (`action_casso_check_key`) requires write access to the provider (Administrators). It is a public method that calls Casso with the API key as superuser: any employee could call it by RPC and spend the Casso quota (2 requests a minute) that the polling fallback needs.
No data migration.

## 19.0.1.0.12

### Fixed
- Casso webhook signature: sort keys inside JSON lists as well as objects.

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
- Field labels carry the provider name (Casso Bank, Account Number, Payment Code Prefix, Webhook URL, API Key), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.0.6

### Fixed
- A webhook signed over a field with a lone surrogate (JSON allows it) no longer ends in an HTTP 500 and a traceback in the server log: it is refused like any wrong signature.

## 19.0.1.0.5

### Fixed
- The note "the customer paid twice" (added in 19.0.1.0.4) is now written only for a transfer that really is a second one. The bank transaction id of the webhook that confirms a payment is kept (new field `casso_txn_id` on `payment.transaction`): a replay of that webhook, or the webhook of a transfer that the "check now" button or the cron found first, no longer leaves a note. Known limit: for a payment confirmed by polling, or before this version, the first webhook that arrives is taken as the confirming transfer.

## 19.0.1.0.4

### Fixed
- The "I have paid, check now" button of the QR page asks Casso at most once per transaction every 30 seconds (new field `casso_last_check` on `payment.transaction`). It was unlimited: a customer pressing it repeatedly could exhaust the API rate limit that the fallback cron of the other payments shares.
- A transfer that Casso reports for a payment already confirmed is no longer dropped silently: a note on the linked order (or invoice) says that the customer may have paid twice, with the bank transaction id.

## 19.0.1.0.3

### Changed
- Code tidy-up, no change in behaviour: the unused `_logger` is removed from `models/payment_provider.py`.
- Docstring of `utils.py` points to `pos_payment_vn_base/vietqr.py`, where the VietQR helpers now live.

## 19.0.1.0.2

### Fixed
- The QR amount is rounded, not truncated, like the amount check does.

## 19.0.1.0.1

### Security
- Two webhooks (or two transfers) with a wrong amount can no longer confirm an order: the amount is checked again when the transaction is already in `error`.

### Fixed
- The payment code is read from the right place in the memo: `utils.find_code` is now `find_codes` and returns every candidate (a bank tag such as `MBVCB` can look like the prefix `MB` plus a code); the webhook keeps the one that belongs to a transaction.
- The cron reads the transfer list once per provider for all pending payments instead of one API call per payment, which passed the cron time limit (and Casso's request quota) on a busy day and rolled everything back. When a code appears in two transfers, the one that matches the amount is used.
- The "we have not received your transfer yet" message stays on the QR page after the customer presses the button; the 3-second poll no longer hides it.

## 19.0.1.0.0

- First release.

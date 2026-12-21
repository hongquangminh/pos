# Changelog

## 19.0.1.1.12

### Security
- The *Check API token* button (`action_sepay_check_token`) requires write access to the provider (Administrators). It is a public method that called SePay with the API token as superuser, so any employee could call it by RPC.
No data migration.

## 19.0.1.1.11

### Changed
- Browser tour of the website checkout (`static/tests/tours/vn_checkout_tour.js`, the same file in every website provider): add to cart, checkout, payment form, redirect to the gateway, callbacks and return page, confirmation page, three scenarios against a mocked gateway. Test bundle and test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.1.10

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.1.9

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.1.8

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.1.7

### Changed
- Field labels carry the provider name (SePay Bank, Account Number, Payment Code Prefix, Webhook URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.1.6

### Fixed
- A body that is not JSON (or not UTF-8) is answered with HTTP 400 instead of an HTTP 500 and a traceback in the server log. (webhook)

## 19.0.1.1.5

### Fixed
- The note "the customer paid twice" (added in 19.0.1.1.4) is now written only for a transfer that really is a second one. The bank transaction id of the webhook that confirms a payment is kept (new field `sepay_txn_id` on `payment.transaction`): a replay of that webhook, or the webhook of a transfer that the "check now" button or the cron found first, no longer leaves a note. Known limit: for a payment confirmed by polling, or before this version, the first webhook that arrives is taken as the confirming transfer.

## 19.0.1.1.4

### Fixed
- The "I have paid, check now" button of the QR page asks SePay at most once per transaction every 30 seconds (new field `sepay_last_check` on `payment.transaction`). It was unlimited: a customer pressing it repeatedly could exhaust the API rate limit that the fallback cron of the other payments shares.
- A transfer that SePay reports for a payment already confirmed is no longer dropped silently: a note on the linked order (or invoice) says that the customer may have paid twice, with the bank transaction id.

## 19.0.1.1.3

### Changed
- Code tidy-up, no change in behaviour: the unused `_logger` is removed from `models/payment_provider.py`.
- Docstring of `utils.py` points to `pos_payment_vn_base/vietqr.py`, where the VietQR helpers now live.

## 19.0.1.1.2

### Fixed
- The QR amount is rounded, not truncated, like the amount check does.

## 19.0.1.1.1

### Security
- Two webhooks (or two transfers) with a wrong amount can no longer confirm an order: the amount is checked again when the transaction is already in `error`.

### Fixed
- The payment code is read from the right place in the memo: `utils.find_code` is now `find_codes` and returns every candidate (a bank tag such as `MBVCB` can look like the prefix `MB` plus a code); the webhook keeps the one that belongs to a transaction.
- The cron reads the transfer list once per provider for all pending payments instead of one API call per payment, which passed the cron time limit on a busy day and rolled everything back. When a code appears in two transfers, the one that matches the amount is used.
- The "we have not received your transfer yet" message stays on the QR page after the customer presses the button; the 3-second poll no longer hides it.

## 19.0.1.1.0

### Changed
- The bank is now picked from the banks of the free **Vietnam Bank List** app (`l10n_vn_bank_list`, new dependency) instead of a built-in list of 44 banks. One list to maintain; banks added there become available here.
- The bank must have a 6-digit NAPAS BIN as its BIC.

### Migration
- Existing records are converted automatically on update: the stored BIN is matched to the bank of the same BIC. A bank deleted from the list is recreated, so no QR loses its bank.

## 19.0.1.0.1

### Changed
- The payment method is now labelled "VietQR (SePay)" so customers can tell it apart from the other Vietnamese VietQR provider when both are enabled at checkout. Existing databases are renamed on update only if the label is still the old "VietQR"; a label you set yourself is kept (Payment Methods > edit the name).

## 19.0.1.0.0

- First release.

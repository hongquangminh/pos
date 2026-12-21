# Changelog

## 19.0.1.2.11

### Security
- A paid answer of the query API is believed only when it names this transaction (`orderId`) and the provider's partner code. MoMo documents no signature for the v2 query answer, so it cannot be checked.
- **MoMo API URL** must be an `https://` address (a constraint on save). Some answers of the gateway carry no signature, so TLS is what authenticates them.

## 19.0.1.2.10

### Fixed
- Refund when MoMo does not answer (timeout, lost connection, HTTP 5xx): core Odoo put the refund transaction in **error**, although MoMo may have made the refund, and refunding the same amount again could pay the customer twice. The refund transaction now stays **pending** with a message to check it in the MoMo portal before refunding again. An HTTP 4xx and an answer that refuses the refund remain an **error**.

## 19.0.1.2.9

### Changed
- Browser tour of the website checkout (`static/tests/tours/vn_checkout_tour.js`, the same file in every website provider): add to cart, checkout, payment form, redirect to the gateway, callbacks and return page, confirmation page, three scenarios against a mocked gateway. Test bundle and test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.2.8

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.2.7

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.2.6

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.2.5

### Changed
- Known issues: a MoMo refund still in progress (`resultCode` 7000 / 7002) stays pending until someone closes it by hand, because the refund query API is not polled yet (issue #131). Documentation only, no code change.

## 19.0.1.2.4

### Changed
- Field labels carry the provider name (MoMo API URL, IPN URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.2.3

### Fixed
- A call with a signature that is not ASCII text (or a signed field with a lone surrogate, which JSON allows) no longer ends in an HTTP 500 and a traceback in the server log: `hmac.compare_digest` raised `TypeError`. It is refused like any wrong signature.
- A body that is not JSON (or not UTF-8) is answered with HTTP 400 instead of an HTTP 500 and a traceback in the server log. (IPN)

## 19.0.1.2.2

### Changed
- Store page: screenshot of MoMo at the payment step of the checkout. No code change.

## 19.0.1.2.1

### Changed
- The app is labelled **Beta** in its name and on its store page until a payment has run against a real account. No payment has run against a MoMo account yet: the create and query calls work against the MoMo public sandbox, the IPN and the payment itself are not verified.

## 19.0.1.2.0

### Added
- **Payment Type** field on the MoMo provider: `captureWallet` (MoMo wallet, default, unchanged), `payWithATM` (domestic ATM card) or `payWithCC` (credit card). It is sent as the `requestType` of the create request; the IPN, the return page and the query cron work the same for every type. Card types are untested and need to be enabled by MoMo for the partner code.

## 19.0.1.1.3

### Fixed
- The customer was sent to the MoMo payment page without its token: the page address returned by MoMo carries a query (`?t=...&s=...`), and the checkout form (a GET form) dropped it. The query now travels as hidden form fields. Found on a first payment against the MoMo sandbox.

## 19.0.1.1.2

### Changed
- Code tidy-up, no change in behaviour: the unused `_logger` is removed from `models/payment_provider.py`.
- Comment in `const.py` now says where the 15-minute page lifetime comes from and why the link window is 60 minutes.

## 19.0.1.1.1

### Security
- Two webhooks (or two payment results) with a wrong amount can no longer confirm an order: the amount is checked again when the transaction is already in `error`.

## 19.0.1.1.0

### Added
- Refunds through MoMo: the **Refund** button of a payment transaction, and the refund wizard of an invoice payment, now call `/v2/gateway/api/refund` (full and partial). MoMo's transaction id is read back from the query API, so nothing is stored on old transactions. MoMo accepts a refund of at least 1,000 VND.

### Fixed
- The sync cron no longer looks at refund transactions (it would have cancelled a refund that was still in progress).

## 19.0.1.0.0

- First release.

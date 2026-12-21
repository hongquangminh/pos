# Changelog

## 19.0.1.1.12

### Security
- The return URL and the IPN must name the provider's terminal (`vnp_TmnCode`), as the POS adapter already required, besides a correct signature.
- **Payment URL** and **VNPay API URL** must be an `https://` address (a constraint on save). Some answers of the gateway carry no signature, so TLS is what authenticates them.

## 19.0.1.1.11

### Fixed
- Refund when VNPay does not answer (timeout, lost connection, HTTP 5xx): core Odoo put the refund transaction in **error**, although VNPay may have made the refund, and refunding the same amount again could pay the customer twice. The refund transaction now stays **pending** with a message to check it in the VNPay portal before refunding again. An HTTP 4xx and an answer that refuses the refund remain an **error**.

## 19.0.1.1.10

### Changed
- Browser tour of the website checkout (`static/tests/tours/vn_checkout_tour.js`, the same file in every website provider): add to cart, checkout, payment form, redirect to the gateway, callbacks and return page, confirmation page, three scenarios against a mocked gateway. Test bundle and test code only: nothing changes in a production page, in the code or in the data.

## 19.0.1.1.9

### Fixed
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 19.0.1.1.8

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 19.0.1.1.7

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 19.0.1.1.6

### Changed
- Field labels carry the provider name (VNPay API URL, IPN URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.1.5

### Fixed
- A call with a signature that is not ASCII text (or a signed field with a lone surrogate, which JSON allows) no longer ends in an HTTP 500 and a traceback in the server log: `hmac.compare_digest` raised `TypeError`. It is refused like any wrong signature.

## 19.0.1.1.4

### Changed
- New store banner and icon (M4X Solutions branding). No change in behaviour.

## 19.0.1.1.3

### Changed
- Code tidy-up, no change in behaviour: the unused `_logger` is removed from `models/payment_provider.py`.

## 19.0.1.1.2

### Fixed
- An IPN whose amount differs from the order is still answered with `RspCode 04`, but the transaction is now put in `error` with the reason, as the return URL already did. Before, the IPN left no trace and the order stayed `draft`.

## 19.0.1.1.1

### Security
- Two webhooks (or two payment results) with a wrong amount can no longer confirm an order: the amount is checked again when the transaction is already in `error`.

## 19.0.1.1.0

### Added
- Refunds through VNPay: the **Refund** button of a payment transaction, and the refund wizard of an invoice payment, now send the VNPay `refund` command (full refund `02`, partial `03`). Code `00` confirms the refund; a status `09` or any other code puts the refund transaction in **error** with VNPay's message. An answer with a bad signature leaves it *pending*, because the money may have left: check it in the VNPay portal.

### Fixed
- The `querydr` cron no longer looks at refund transactions (it would have cancelled a refund that was still pending).

## 19.0.1.0.0

- First release.

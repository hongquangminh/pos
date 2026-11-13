# Changelog

## 19.0.1.1.4

### Changed
- Field labels carry the provider name (VNPay Sandbox, API URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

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

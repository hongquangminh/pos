# Changelog

## 19.0.1.1.2

### Changed
- Field labels carry the provider name (ZaloPay Sandbox, API URL), so installing several provider apps together no longer logs "Two fields have the same label" warnings. Vietnamese translations updated. No behaviour change.

## 19.0.1.1.1

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.0, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.1.0

### Added
- Refunds through ZaloPay: a POS refund line calls `/v2/refund` (full or partial). ZaloPay only confirms it received the request, so the refund stays pending until the base cron sees `/v2/query_refund` answer success. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

# Changelog

## 19.0.1.2.0

### Added
- Ships the ZaloPay logo (`static/img/logo.png`, the one the ZaloPay website uses; a trademark of its owner, used here only to identify the integration). With `pos_payment_vn_base` 19.0.1.2.0 or later, the POS payment screen shows it on the ZaloPay payment methods instead of the generic card icon. No change when the base is older.

## 19.0.1.1.1

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.0, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.1.0

### Added
- Refunds through ZaloPay: a POS refund line calls `/v2/refund` (full or partial). ZaloPay only confirms it received the request, so the refund stays pending until the base cron sees `/v2/query_refund` answer success. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

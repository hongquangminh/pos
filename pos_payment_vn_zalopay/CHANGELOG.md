# Changelog

## 19.0.1.1.1

### Changed
- Store page: screenshot of the ZaloPay payment method form. No code change.

## 19.0.1.1.0

### Added
- Refunds through ZaloPay: a POS refund line calls `/v2/refund` (full or partial). ZaloPay only confirms it received the request, so the refund stays pending until the base cron sees `/v2/query_refund` answer success. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

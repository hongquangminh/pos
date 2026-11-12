# Changelog

## 19.0.1.1.3

### Changed
- Store page: screenshot of MoMo at the payment step of the checkout. No code change.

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

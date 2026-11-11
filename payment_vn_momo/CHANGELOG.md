# Changelog

## 19.0.1.1.0

### Added
- Refunds through MoMo: the **Refund** button of a payment transaction, and the refund wizard of an invoice payment, now call `/v2/gateway/api/refund` (full and partial). MoMo's transaction id is read back from the query API, so nothing is stored on old transactions. MoMo accepts a refund of at least 1,000 VND.

### Fixed
- The sync cron no longer looks at refund transactions (it would have cancelled a refund that was still in progress).

## 19.0.1.0.0

- First release.

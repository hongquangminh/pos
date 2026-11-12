# Changelog

## 19.0.1.1.2

### Changed
- Store page: screenshot of the POS payment method form. No code change.

## 19.0.1.1.1

### Changed
- When `pos_payment_vn_base` on the server is older than 19.0.1.1.0, Odoo now stops loading this app with a message that names the version to update to, instead of a bare `ImportError`. Update the base app with this one.

## 19.0.1.1.0

### Added
- Refunds through MoMo: a POS refund line calls `/v2/gateway/api/refund` (full or partial; MoMo accepts at least 1,000 VND). `resultCode` 0 confirms it; 7000 / 7002 keep it pending (check the MoMo portal); anything else is a refusal and the cashier can transfer by hand. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

# Changelog

## 19.0.1.1.0

### Added
- Refunds through MoMo: a POS refund line calls `/v2/gateway/api/refund` (full or partial; MoMo accepts at least 1,000 VND). `resultCode` 0 confirms it; 7000 / 7002 keep it pending (check the MoMo portal); anything else is a refusal and the cashier can transfer by hand. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

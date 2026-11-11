# Changelog

## 19.0.1.1.0

### Added
- Refunds through VNPay: a POS refund line sends the VNPay `refund` command (full `02`, partial `03`). Code `00` confirms it; an answer with a bad signature leaves it pending (the money may have left); any other code is a refusal and the cashier can transfer by hand. Requires `pos_payment_vn_base` 19.0.1.1.0.

## 19.0.1.0.0

- First release.

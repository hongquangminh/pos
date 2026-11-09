# Changelog

## 19.0.1.0.1

### Fixed
- Cancelling a payment after the PayOS link expired (15 minutes) now closes it: an `EXPIRED` status is treated like `CANCELLED`, so the cashier can switch to another payment method.

## 19.0.1.0.0

- First release.

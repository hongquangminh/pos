# Changelog

## 19.0.1.0.1

### Security
- `pos_create` now checks that the caller can read the POS config before switching to `sudo()`, so a POS user can no longer create or cancel QR payments on a store or company they cannot access.
- Order validation only accepts a paid QR transfer of the same POS config that is not already linked to another payment, and links it to the order. A missing line uuid never matches.

### Fixed
- After a browser reload, cancelling a waiting payment line no longer discards a transfer that was already paid: the line stays and the cashier can complete it.

## 19.0.1.0.0

- First release.

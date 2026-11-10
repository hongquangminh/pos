# Changelog

## 19.0.1.1.1

#
## 19.0.1.1.0

### Changed
- The bank is now picked from the banks of the free **Vietnam Bank List** app (`l10n_vn_bank_list`, new dependency) instead of a built-in list of 44 banks. One list to maintain; banks added there become available here.
- The bank must have a 6-digit NAPAS BIN as its BIC.

### Migration
- Existing records are converted automatically on update: the stored BIN is matched to the bank of the same BIC. A bank deleted from the list is recreated, so no QR loses its bank.

## 19.0.1.0.2

### Fixed
- The Casso account form requires the webhook secret, so an account can no longer be saved without it and then reject every Casso webhook at the counter.

## 19.0.1.0.1

### Fixed
- Cancelling a QR whose transfer already arrived looks up Casso once instead of twice (up to 5 API requests instead of 10, within Casso's rate limit).

## 19.0.1.0.0

- First release.

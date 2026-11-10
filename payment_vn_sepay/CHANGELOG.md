# Changelog

## 19.0.1.1.1

#
## 19.0.1.1.0

### Changed
- The bank is now picked from the banks of the free **Vietnam Bank List** app (`l10n_vn_bank_list`, new dependency) instead of a built-in list of 44 banks. One list to maintain; banks added there become available here.
- The bank must have a 6-digit NAPAS BIN as its BIC.

### Migration
- Existing records are converted automatically on update: the stored BIN is matched to the bank of the same BIC. A bank deleted from the list is recreated, so no QR loses its bank.

## 19.0.1.0.1

### Changed
- The payment method is now labelled "VietQR (SePay)" so customers can tell it apart from the other Vietnamese VietQR provider when both are enabled at checkout. Existing databases are renamed on update only if the label is still the old "VietQR"; a label you set yourself is kept (Payment Methods > edit the name).

## 19.0.1.0.0

- First release.

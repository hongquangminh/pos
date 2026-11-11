# Changelog

## 19.0.1.1.0

### Added
- Refunds through VNPay: the **Refund** button of a payment transaction, and the refund wizard of an invoice payment, now send the VNPay `refund` command (full refund `02`, partial `03`). Code `00` confirms the refund; a status `09` or any other code puts the refund transaction in **error** with VNPay's message. An answer with a bad signature leaves it *pending*, because the money may have left: check it in the VNPay portal.

### Fixed
- The `querydr` cron no longer looks at refund transactions (it would have cancelled a refund that was still pending).

## 19.0.1.0.0

- First release.

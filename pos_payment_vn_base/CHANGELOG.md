# Changelog

## 19.0.1.1.0

### Added
- Helpers for adapters, so a provider no longer copies them: `account._vn_http_json()` (calls the provider, returns its JSON object, any network or format failure is a `UserError`), `account._vn_base_url()`, `account._vn_new_reference()`, `intent._find_by_ref(account, provider_ref)`, and `VnCustomerPageMixin` for the pages a provider sends the customer's phone back to.

### Changed
- `_verify_webhook` and `_parse_webhook` have a safe default (reject / nothing) instead of raising `NotImplementedError`: an adapter whose provider calls a route of its own no longer has to stub them. No change for a provider that implements them.
- The "is not reachable" message is one translatable string in this module (`Không kết nối được %s: %s`), shared by the adapters that use `_vn_http_json`.
## 19.0.1.0.3

### Fixed
- The polling cron expires a pending QR after 30 minutes even when the provider cannot be reached (a revoked key or an outage no longer keeps it pending forever or logs an `ERROR` traceback every 2 minutes). A failing query is logged as a warning.
- A QR that was just cancelled or expired is checked again 6 hours later, not on the next cron run, which spent provider API quota (Casso allows 2 requests per minute).

## 19.0.1.0.2

### Fixed
- Cancelling a QR payment always closes the payment: if the provider refuses or cannot be reached, the cashier is no longer stuck with the QR dialog open (the provider's status is still checked first, so a transfer that already arrived stays `paid`).
- Pressing Esc on the QR dialog while the connection drops no longer leaves the payment line waiting for 20 minutes.
- A second transfer on the same QR, or money arriving for a cancelled QR after a browser reload, now alerts the cashier. Each mismatch is shown once.
- With several Vietnam QR payment methods on one POS, a terminal only reacts to the bus messages of its own method instead of calling the server for all of them.

## 19.0.1.0.1

### Security
- `pos_create` now checks that the caller can read the POS config before switching to `sudo()`, so a POS user can no longer create or cancel QR payments on a store or company they cannot access.
- Order validation only accepts a paid QR transfer of the same POS config that is not already linked to another payment, and links it to the order. A missing line uuid never matches.

### Fixed
- After a browser reload, cancelling a waiting payment line no longer discards a transfer that was already paid: the line stays and the cashier can complete it.

## 19.0.1.0.0

- First release.

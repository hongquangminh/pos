# Changelog

## 19.0.1.0.2

### Fixed
- The Casso account form requires the webhook secret, so an account can no longer be saved without it and then reject every Casso webhook at the counter.

## 19.0.1.0.1

### Fixed
- Cancelling a QR whose transfer already arrived looks up Casso once instead of twice (up to 5 API requests instead of 10, within Casso's rate limit).

## 19.0.1.0.0

- First release.

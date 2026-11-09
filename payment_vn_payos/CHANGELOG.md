# Changelog

## 19.0.1.0.1

### Fixed
- The payment amount sent to PayOS is rounded to the nearest dong instead of truncated.
- The webhook route no longer creates a session for every call (`save_session=False`, like the return route).

## 19.0.1.0.0

- First release.

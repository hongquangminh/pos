# Changelog

## 20.0.1.0.6

### Fixed
- Bank reconciliation runs in the receiving account's company (`with_company`) in multi-company databases.
### Added
- Vietnamese translations for reconcile fields, filters, action and cron.

## 20.0.1.0.5

### Documentation
- User guide (`doc/index.rst`, README): website payments reconcile with Odoo Enterprise's standard automatic reconciliation (no extra app), and how to reconcile MoMo, VNPay and ZaloPay settlements by hand.

### Tests
- Identify Customer: a QR payment is reconciled with the session entry of the exact amount, not the first one that is big enough.

## 20.0.1.0.4

### Fixed
- Banner: it still said "Odoo 19" (copied from the 19.0 release); it now says "Odoo 20".
- Store page (`static/description/index.html`): apps.odoo.com runs the page through Odoo's HTML sanitizer, which drops `flex`, `gap`, `align-items`, `background`, `border-left`, `box-shadow`, `position` and `overflow`. Check-mark and step rows lost their spacing and number badges, the highlighted notes lost their background, the Support box showed white text on white, and the hidden page title leaked over the banner. The page now uses only markup the store keeps. `&dstrok;` is written as a numeric entity (the store showed it literally). No code change.

## 20.0.1.0.3

### Changed
- Store page (`static/description/index.html`) redesigned for readability: hero with key facts, numbered setup steps, framed screenshots with captions, clearer notices, requirements placed before setup. Same facts and screenshots, no code change.

## 20.0.1.0.2

### Documentation
- New user guide `doc/index.rst` (also meant for the Documentation tab of the Odoo Apps page). No code change.

## 20.0.1.0.1

### Changed
- Ported to Odoo 20.0.

## 19.0.1.0.1

### Changed
- New store banner and icon (M4X Solutions branding). No change in behaviour.

## 19.0.1.0.0

- First release: matches paid POS QR payments with bank statement lines and reconciles them with the POS session payment.

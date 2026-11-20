# pos: Odoo 19/20 Vietnam payment addons

Addons for POS and website payments with Vietnamese providers (PayOS, SePay, Casso, VNPay, MoMo, ZaloPay), sold separately on Odoo Apps by M4X Solutions. Default branch `19.0` is Odoo 19; branch `20.0` is the Odoo 20 port (`20.0.x` versions, `vn.bank` instead of `res.bank`, async `payment.data` processing); every module is for one Odoo version only. Module list and flows: `README.md`. CI/CD and PR-Agent: `docs/ci-cd.md`, `docs/pr-agent.md`.

## Rules that are easy to break

- **Community only.** No module may depend on Odoo Enterprise and no Enterprise code or licence text may enter the repo (CI greps for it). Tests that need Enterprise run locally, never in CI.
- **Every module change = version bump + changelog.** Raise `version` in `__manifest__.py`, the `Version:` line in the module `README.md`, and add an entry at the top of the module `CHANGELOG.md`. A module that was never released (still 19.0.1.0.0) is changed without a bump. `.github/scripts/check_versions.py` fails CI when the three disagree.
- **POS and website apps are independent products.** `pos_payment_vn_<p>` and `payment_vn_<p>` must not depend on each other, so each keeps its own `utils.py`. The shared parts (signatures, VietQR) must stay identical: `.github/scripts/check_utils_sync.py` fails CI on drift. Put code shared by POS adapters in `pos_payment_vn_base`, not in a copy. CI installs all modules in one database, so `.github/scripts/check_depends.py` fails when a module imports or references (`<module>.<xml_id>`) another module of the repo that is not in its `depends`.
- **Base API guard.** An adapter that starts using something new from `pos_payment_vn_base` must raise `BASE_MIN_VERSION` in its `__init__.py` to the base version that added it. CI only checks that the guard exists and is not newer than the base.
- **Prices.** `pos_payment_vn_base` and `l10n_vn_bank_list` are free and `pos_payment_vn_reconcile` has no `price`; each provider adapter is 29 EUR (`price`/`currency` in the manifest). The store adds the price of a module's dependencies to its own, so never price the base without repricing the adapters; a manifest error unpublishes every module of the repo. An app is labelled Beta (manifest `name`, README title, store page) until one payment has gone end to end through it, notification included, on a real account or on the provider's own sandbox (SePay Test Mode, ZaloPay sandbox count); remove the label with a bump once one has.
- **Store page markup.** apps.odoo.com sanitizes `static/description/index.html` with Odoo's `_style_whitelist`: `flex`, `gap`, `align-items`, `background`, `box-shadow`, `position`, `overflow` and `border-left` are dropped, so use `display:table-cell`, `background-color`, `border-left-*` and numeric entities. `.github/scripts/check_store_html.py` fails CI on anything the store strips.
- **Store text is English** (name, summary, `static/description/index.html`, README). Vietnamese goes in `i18n/vi.po`; each entry needs its `#. module:` line or `-u` crashes (`test_translations.py` guards it).
- **Secrets** live in Odoo records (`vn.payment.account` for POS, `payment.provider` for website), never in the repo, logs or the POS client payload. Webhook and IPN signatures are compared with `hmac.compare_digest`; every `pos_*` RPC checks the caller's access to the `pos.config` before any `sudo()`.
- **Commits in crons** go through a helper that skips `cr.commit()` under `modules.module.current_test` (a test cursor cannot commit); see `vn.payment.intent._commit_poll`.

## Tests

Odoo exits 0 even when tests fail, so CI fails on any `ERROR`/`CRITICAL` log line. Locally, use an Odoo 19 Community checkout and a Postgres:

```
odoo-bin --addons-path=<odoo>/addons,<this repo> -d <db> -i <modules> --test-enable --test-tags /<module1>,/<module2> --stop-after-init
```

Tests of `pos_payment_vn_base` live in `pos_payment_vn_payos/tests/test_base_*.py` (the base has no test folder). Run `ruff check .` before pushing (config in `ruff.toml`).

## Working on a PR

Branch from `19.0`, open the PR as Ready (not draft), and write what was and was not run (CI is the first full test run for most changes). Do not touch `.github/workflows/pr-agent.yml`, `deploy.yml` or `deploy/` unless the task is about CI/CD.

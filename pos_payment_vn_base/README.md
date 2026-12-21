# POS Vietnam QR Pay (`pos_payment_vn_base`)

Bank QR payments in the Odoo 19 Point of Sale, confirmed by the payment provider's webhook instead of the cashier's eyes. This module is the framework; it needs one provider adapter: `pos_payment_vn_payos`, `pos_payment_vn_sepay`, `pos_payment_vn_casso`, `pos_payment_vn_vnpay`, `pos_payment_vn_momo`, or `pos_payment_vn_zalopay`.

- Version: 19.0.1.5.4 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## Install

1. Install the Python dependency in the Odoo environment: `pip install qrcode` (the QR image is built on the server as an inline SVG).
2. Put the module in your addons path, update the apps list, install **POS Vietnam QR Pay** (and the provider adapter).

Requirements: Odoo 19.0 with Point of Sale, POS currency VND, a public HTTPS `web.base.url` so the provider can reach the webhook. With several databases on one Odoo, set `--db-filter`: the webhook route is public and cannot choose a database. Not usable on Odoo Online (third-party apps are not allowed).

## Configure (per store)

**Quick way:** *Point of Sale > Configuration > VN QR Quick Setup*. Pick the provider and name the store; the wizard creates the receiving account and the payment method (bank journal) and adds it to a new or an existing Point of Sale, then opens the account for the provider keys. Pick an existing account to add it to another Point of Sale. Steps 1 and 2 below are the same thing done by hand.

![Quick Setup wizard](static/description/quick_setup.jpg)

1. *Point of Sale > Configuration > VN QR Receiving Accounts*: create one account per store or channel and fill in the provider keys (see the adapter's README). Keys are readable by the system group only and never sent to the browser.
1b. Press **Check Connection** on the account: without a payment, it tells whether the webhook URL is a public HTTPS address and whether the provider accepts the keys (what each adapter can check is in its README); the verdict stays on the form. Run it again after every change of keys, mode or `web.base.url`.
2. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)** and pick the receiving account. The journal must be a bank journal.
3. Several stores in one company: Odoo's own rules only separate companies, so every POS user of the company would see the QR takings and refunds of every store. Put the staff of a store in *Restricted to Users* on its receiving account: only they and Administrators then see that account, its payments and refunds, and can create, check, cancel or refund QR payments on it (POS managers not on the list lose access too). Empty list = no restriction. The POS itself (opening a session, cash payments) stays open to every user of the company: Odoo has no per-store user restriction.
4. Every attempt is listed in *Point of Sale > Reporting > VN QR Payments* (pending, paid, mismatch, cancelled, expired).

## Behaviour to know

- A QR payment line cannot be forced as done, and the server refuses to pay an order whose QR line has no confirmed transfer for that exact line and amount.
- Reloading the POS (F5) re-attaches to the same payment: no second QR, no second charge.
- Money that arrives after cancel or expiry, or with a different amount, becomes `mismatch` and the cashier is alerted with the order reference. Replays of the same transaction change nothing.
- If a webhook is lost, the POS polls (every 3 s the first minute, then every 10 s), the cashier can press *Check payment status*, and a cron (every 2 min) re-queries the provider. A QR still pending after 30 minutes is expired by the cron, even when the provider cannot be reached.
- Refunds: with an adapter that has a refund API (VNPay, MoMo, ZaloPay) the POS refund line sends the money back through the provider; with the bank-transfer adapters (PayOS, SePay, Casso) the cashier transfers by hand and confirms in the POS. Both leave a trace: a row in *Point of Sale > Reporting > VN QR Refunds* (a manual transfer is *Done by hand*, with who confirmed it) and a note (who, how much) on the original order, and *VN QR Payments* shows how much of each payment was refunded. Odoo cannot see the bank transfer itself: it records the cashier's confirmation. Every refund is then compared with the refund order the POS syncs (a cron, 6 hours later, so an offline POS has time to sync): a refund that no refund order holds, or whose refund order shows another amount or refunds another order, is flagged *Needs review* in *VN QR Refunds*, noted on the original order and given as a to-do to the POS managers of the company. Electronic invoicing is not included; use your localization's modules.

## Tests

This module has no `tests` folder of its own: its tests (RPCs, cron, webhook controller) are in `pos_payment_vn_payos/tests/test_base_*.py`, so run them with `--test-tags /pos_payment_vn_payos`.

## Before you go live

This module moves real money. Test the full flow (QR, webhook, confirmation, cancel, retry) with a **small amount**, on a separate receiving account or POS if possible, before production. Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Not affiliated with any payment provider.

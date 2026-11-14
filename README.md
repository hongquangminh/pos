# pos

Odoo 20.0 addons for Point of Sale integrations (Vietnam online payments). Branch `19.0` is the Odoo 19 release; versions are `19.0.x` there and `20.0.x` here.

One-line roles; every module has its own `README.md`. `payment_vn_*` apps (website, portal, invoice links) do not depend on the POS apps.

| Module | Role |
| --- | --- |
| `pos_payment_vn_base` | Receiving account (`vn.payment.account`, one per store), `vn.payment.intent`, webhook controller, POS `vn_qr` payment interface |
| `pos_payment_vn_payos` | PayOS adapter (payment link, signed webhook, query) |
| `payment_vn_payos` | PayOS payment provider for website, portal and invoice links |
| `pos_payment_vn_sepay` | SePay adapter (VietQR built locally, webhook by memo code, optional API fallback) |
| `payment_vn_sepay` | SePay payment provider for website, portal and invoice links |
| `pos_payment_vn_casso` | Casso adapter (VietQR built locally, Webhook V2 by memo code, optional API fallback) |
| `payment_vn_casso` | Casso payment provider for website, portal and invoice links |
| `pos_payment_vn_vnpay` | VNPay adapter (gateway; the QR is a short Odoo link to the signed VNPay page; IPN, return page, `querydr`) |
| `payment_vn_vnpay` | VNPay payment provider for website, portal and invoice links |
| `pos_payment_vn_momo` | MoMo adapter (wallet gateway; IPN, return page, query API) |
| `payment_vn_momo` | MoMo payment provider for website, portal and invoice links |
| `pos_payment_vn_zalopay` | ZaloPay adapter (gateway; NAPAS VietQR from the API, callback, `/v2/query`) |
| `payment_vn_zalopay` | ZaloPay payment provider for website, portal and invoice links |
| `pos_payment_vn_reconcile` | Matches paid QR payments (PayOS, SePay, Casso) with bank statement lines and reconciles them |
| `l10n_vn_bank_list` | Data only: 53 Vietnamese `res.bank` records with the NAPAS BIN (free, LGPL-3) |

## How it works

This is the POS flow (`pos_payment_vn_*`); the website modules (`payment_vn_*`) are described in their own README.

1. The cashier picks a payment method with *Integrate with* = **Vietnam QR (webhook)**. The POS creates an intent, the adapter prepares the payment (PayOS, MoMo and ZaloPay: a payment created through the provider's API; SePay and Casso: a static VietQR built locally with a unique memo code; VNPay: a short link of Odoo to the signed VNPay page), the POS shows the QR.
2. The customer pays. The provider calls `/vn_pay/<provider>/<account_id>/webhook` (`payos`, `sepay` or `casso`; VNPay calls `GET /vn_pay/vnpay/ipn`, one URL per terminal; MoMo calls `POST /vn_pay/momo/<account_id>/ipn`; ZaloPay calls `POST /vn_pay/zalopay/<account_id>/callback`, given with each order); the call is authenticated (signature for all but SePay, which sends an API key) and the intent becomes `paid` (or `mismatch` if the amount differs).
3. The server notifies the POS (`pos.config._notify`), the POS reads the state and completes the payment line. The POS also polls (every 3 s the first minute, then every 10 s), and a cron (every 2 min) queries the provider for intents whose webhook never arrived (SePay and Casso need the optional API token/key for this).

Counter behaviour: the QR is also shown on the customer display (`qrPaymentData`); *Check payment status* asks the provider immediately; a reload (F5) re-attaches to the same intent through the payment line uuid (no second QR, no second charge); money arriving after cancel/expiry becomes `mismatch` and the cashier gets an alert with the order reference. Amounts are integer VND.

Safety rules:

- A QR line cannot be forced done in the POS (`isForceDoneAllowed` is false), and `pos.order.action_pos_order_paid` refuses an order whose positive `vn_qr` line has no `paid` intent for that exact line uuid and amount. Negative (refund) lines go through the provider when the adapter has a refund API (VNPay, MoMo, ZaloPay: `vn.payment.refund`, written and committed before the provider is called), else the cashier confirms a manual transfer.
- Intent states change under a row lock and only from `pending`: `pending -> paid | mismatch | cancelled | expired`. A concurrent cancel cannot overwrite a paid intent. Money that arrives after the intent was closed becomes `mismatch`; a second provider transaction on the same link becomes a separate `mismatch` row (`<ref>#<txn>`); replays of a transaction change nothing.
- The cron also re-queries `cancelled`/`expired` intents (every 6 h, for 3 days) so a lost webhook cannot hide a payment.

Provider keys are stored on `vn.payment.account` (system group only) and never sent to the POS.

## Setup (per store)

1. At the provider (exact steps in each adapter's README): PayOS: create a payment channel, note client ID, API key, checksum key. SePay and Casso: link the bank account and add a webhook. VNPay, MoMo, ZaloPay: get the merchant credentials.
2. *Point of Sale > Configuration > VN QR Receiving Accounts*: create an account, fill the keys. PayOS: **Register Webhook** (needs a public HTTPS `web.base.url`). SePay, Casso and VNPay: copy the Webhook/IPN URL into the provider. MoMo and ZaloPay: nothing to register, the URL travels with every request.
3. On the payment method: *Integrate with* = Vietnam QR, pick the receiving account. Journal type must be bank. POS currency must be VND.

With several databases on one Odoo, set `--db-filter` (or a `dbfilter` per domain): the webhook route is `auth='public'` and cannot choose a database.

## More

- Test status of each module: `docs/status.md`.
- Prices, Beta label, licence and store rules: `CLAUDE.md` and `docs/`.
- Refunds are automatic through VNPay, MoMo and ZaloPay (POS and website); PayOS, SePay and Casso refunds stay manual. Electronic invoices use the standard `l10n_vn_edi_viettel_pos`.

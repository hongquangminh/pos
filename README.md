# pos

Odoo 19.0 addons for Point of Sale integrations (Vietnam online payments).

| Module | Role |
| --- | --- |
| `pos_payment_vn_base` | `vn.payment.account` (one per store/channel), `vn.payment.intent`, webhook controller, POS `PaymentInterface` (`vn_qr`) |
| `pos_payment_vn_payos` | PayOS adapter: create/cancel/query payment, webhook signature |
| `pos_payment_vn_sepay` | SePay adapter: VietQR built locally, webhook matched by transfer memo code, optional transactions-API fallback |
| `payment_vn_payos` | Standard Odoo payment provider for website checkout, portal and invoice links (redirect to PayOS checkout, signed webhook, return check, cron). Depends only on `payment`; independent from the POS modules |
| `payment_vn_sepay` | Standard Odoo payment provider for website checkout, portal and invoice links with SePay (static VietQR page built locally, webhook with API key matched by memo code, optional transactions-API fallback, cron). Depends on `payment` and the free `l10n_vn_bank_list`; independent from the POS modules |
| `pos_payment_vn_casso` | Casso adapter: VietQR built locally, Webhook V2 (HMAC-SHA512 signature) matched by transfer memo code, optional transactions-API fallback |
| `payment_vn_casso` | Standard Odoo payment provider for website checkout, portal and invoice links with Casso (static VietQR page built locally, Webhook V2 HMAC-SHA512 signature matched by memo code, optional transactions-API fallback, cron). Depends only on `payment`; independent from the POS modules |
| `pos_payment_vn_vnpay` | VNPay adapter: a payment gateway, not a bank transfer. The QR holds a short link of Odoo that forwards the phone to the signed VNPay payment page; result by IPN (`GET /vn_pay/vnpay/ipn`, HMAC-SHA512), signed return page and `querydr` polling |
| `payment_vn_vnpay` | Standard Odoo payment provider for website checkout, portal and invoice links with VNPay (redirect to the VNPay payment page with VNPAY-QR / card / bank choice, signed return and IPN answered with `RspCode`, `querydr` cron). Depends only on `payment`; independent from the POS modules |
| `l10n_vn_bank_list` | Data only: 53 Vietnamese `res.bank` records with the NAPAS BIN in `bic` (what `l10n_vn` puts in the VietQR). Free, LGPL-3 |

## How it works

1. The cashier picks a payment method with *Integrate with* = **Vietnam QR (webhook)**. The POS creates an intent, the adapter creates the PayOS payment, the POS shows the QR.
2. The customer pays. PayOS calls `/vn_pay/payos/<account_id>/webhook`; the signature is verified with that account's checksum key and the intent becomes `paid` (or `mismatch` if the amount differs).
3. The server notifies the POS (`pos.config._notify`), the POS reads the state and completes the payment line. The POS also polls every 3 s, and a cron (every 2 min) queries PayOS for intents whose webhook never arrived.

Counter behaviour: the QR is also shown on the customer display (`qrPaymentData`); *Check payment status* asks PayOS immediately; a reload (F5) re-attaches to the same intent through the payment line uuid (no second QR, no second charge); money arriving after cancel/expiry becomes `mismatch` and the cashier gets an alert with the order reference. Amounts are integer VND.

Safety rules (design review #2):

- A QR line cannot be forced done in the POS (`isForceDoneAllowed` is false), and `pos.order.action_pos_order_paid` refuses an order whose positive `vn_qr` line has no `paid` intent for that exact line uuid and amount. Negative (refund) lines ask the cashier to confirm a manual transfer.
- Intent states change under a row lock and only from `pending`: `pending -> paid | mismatch | cancelled | expired`. A concurrent cancel cannot overwrite a paid intent. Money that arrives after the intent was closed becomes `mismatch`; a second provider transaction on the same link becomes a separate `mismatch` row (`<ref>#<txn>`); replays of a transaction change nothing.
- The cron also re-queries `cancelled`/`expired` intents (every 6 h, for 3 days) so a lost webhook cannot hide a payment.

Provider keys are stored on `vn.payment.account` (system group only) and never sent to the POS.

## Setup (per store)

1. Settings of PayOS: create a payment channel, note client ID, API key, checksum key.
2. *Point of Sale > Configuration > VN QR Receiving Accounts*: create an account, fill the keys, **Register Webhook** (needs a public HTTPS `web.base.url`).
3. On the payment method: *Integrate with* = Vietnam QR, pick the receiving account. Journal type must be bank. POS currency must be VND.

With several databases on one Odoo, set `--db-filter` (or a `dbfilter` per domain): the webhook route is `auth='public'` and cannot choose a database.

## Status

- First real PayOS payment passed on staging on 2026-11-05 (2.000đ): the webhook closed the dialog and the payload matched the code's assumptions. The edge cases of the staging guide (cancel, expiry, short/late payment, replay, F5, several accounts) are still being run before release.
- Refunds are manual in phase 1 (transfer back, then record it in the POS with a reason).
- Electronic invoices use the standard `l10n_vn_edi_viettel_pos`; nothing is added here.

## Odoo Apps

The payment modules are `OPL-1`. Pricing (volume first): `pos_payment_vn_base` is free (no `price` in the manifest), each provider adapter is 29 EUR (`pos_payment_vn_payos`, `pos_payment_vn_sepay`, `pos_payment_vn_casso`, `pos_payment_vn_vnpay`), so a one-provider customer pays 29 EUR. `payment_vn_payos`, `payment_vn_sepay`, `payment_vn_casso` and `payment_vn_vnpay` (website, portal and invoice links; depend on `payment`, `payment_vn_sepay` and `payment_vn_casso` also on the free `l10n_vn_bank_list`) are also 29 EUR. The store adds the price of a module's dependencies to its own, so never put a price on `pos_payment_vn_base` again without repricing the adapters. Author M4X Solutions. `l10n_vn_bank_list` is free and `LGPL-3` (a funnel to the paid modules). The store reads the manifest, `static/description/` (`icon.png`, `banner.png`, `index.html`) and the `19.0` branch of this repository, so a manifest error unpublishes every module in it. Keep module names and descriptions in English.

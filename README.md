# pos

Odoo 19.0 addons for Point of Sale integrations (Vietnam online payments).

| Module | Role |
| --- | --- |
| `pos_payment_vn_base` | `vn.payment.account` (one per store/channel), `vn.payment.intent`, webhook controller, POS `PaymentInterface` (`vn_qr`) |
| `pos_payment_vn_payos` | PayOS adapter: create/cancel/query payment, webhook signature. Depends on the base only |
| `pos_payment_vn_sepay` | SePay adapter: VietQR built locally, webhook matched by transfer memo code, optional transactions-API fallback. Depends on the base and the free `l10n_vn_bank_list` |
| `payment_vn_payos` | Standard Odoo payment provider for website checkout, portal and invoice links (redirect to PayOS checkout, signed webhook, return check, cron). Depends only on `payment`; independent from the POS modules |
| `payment_vn_sepay` | Standard Odoo payment provider for website checkout, portal and invoice links with SePay (static VietQR page built locally, webhook with API key matched by memo code, optional transactions-API fallback, cron). Depends on `payment` and the free `l10n_vn_bank_list`; independent from the POS modules |
| `pos_payment_vn_casso` | Casso adapter: VietQR built locally, Webhook V2 (HMAC-SHA512 signature) matched by transfer memo code, optional transactions-API fallback. Depends on the base and the free `l10n_vn_bank_list` |
| `payment_vn_casso` | Standard Odoo payment provider for website checkout, portal and invoice links with Casso (static VietQR page built locally, Webhook V2 HMAC-SHA512 signature matched by memo code, optional transactions-API fallback, cron). Depends on `payment` and the free `l10n_vn_bank_list`; independent from the POS modules |
| `pos_payment_vn_vnpay` | VNPay adapter: a payment gateway, not a bank transfer. The QR holds a short link of Odoo that forwards the phone to the signed VNPay payment page; result by IPN (`GET /vn_pay/vnpay/ipn`, HMAC-SHA512), signed return page and `querydr` polling |
| `payment_vn_vnpay` | Standard Odoo payment provider for website checkout, portal and invoice links with VNPay (redirect to the VNPay payment page with VNPAY-QR / card / bank choice, signed return and IPN answered with `RspCode`, `querydr` cron). Depends only on `payment`; independent from the POS modules |
| `pos_payment_vn_momo` | MoMo adapter: a wallet gateway, not a bank transfer. The QR is the MoMo payment QR from the `create` API (scanned inside the MoMo app); result by IPN (`POST /vn_pay/momo/<account_id>/ipn`, HMAC-SHA256, answered 204), signed return page and query API polling. No webhook to register: the IPN URL travels with every request |
| `payment_vn_momo` | Standard Odoo payment provider for website checkout, portal and invoice links with MoMo (redirect to the MoMo payment page, wallet payment, signed return and IPN answered 204, query cron). Depends only on `payment`; independent from the POS modules |
| `pos_payment_vn_zalopay` | ZaloPay adapter: a payment gateway. Odoo creates an order through the ZaloPay API and the POS shows the returned NAPAS VietQR; result by callback (`POST /vn_pay/zalopay/<account_id>/callback`, HMAC-SHA256 with Key 2, sent as the order's `callback_url`) and `/v2/query` polling |
| `payment_vn_zalopay` | Standard Odoo payment provider for website checkout, portal and invoice links with ZaloPay (redirect to the ZaloPay gateway, callback answered with `return_code`, signed return, `/v2/query` cron). Depends only on `payment`; independent from the POS modules |
| `pos_payment_vn_shopeepay` | ShopeePay adapter: Merchant Presented Mode dynamic QR the customer scans in the ShopeePay app; callback (not trusted, it only triggers a signed *Check Transaction Status* call), polling cron, *Invalidate QR* on cancel. Built from the public docs, not yet run against a real ShopeePay account. Depends on the base only |
| `payment_vn_shopeepay` | Standard Odoo payment provider for website checkout, portal and invoice links with ShopeePay Checkout (redirect to the ShopeePay page, signed status call on return, callback and cron). Built from the public docs, not yet run against a real ShopeePay account. Depends only on `payment`; independent from the POS modules |
| `pos_payment_vn_reconcile` | Matches paid QR payments (PayOS, SePay, Casso) with bank statement lines by the memo code and reconciles them with the POS session payment on the outstanding account, partial by partial. Depends on the base only |
| `l10n_vn_bank_list` | Data only: 53 Vietnamese `res.bank` records with the NAPAS BIN in `bic` (what `l10n_vn` puts in the VietQR). Free, LGPL-3 |

## How it works

This is the POS flow (`pos_payment_vn_*`); the website modules (`payment_vn_*`) are described in their own README.

1. The cashier picks a payment method with *Integrate with* = **Vietnam QR (webhook)**. The POS creates an intent, the adapter prepares the payment (PayOS, MoMo, ZaloPay and ShopeePay: a payment created through the provider's API; SePay and Casso: a static VietQR built locally with a unique memo code; VNPay: a short link of Odoo to the signed VNPay page), the POS shows the QR.
2. The customer pays. The provider calls `/vn_pay/<provider>/<account_id>/webhook` (`payos`, `sepay` or `casso`; VNPay calls `GET /vn_pay/vnpay/ipn`, one URL per terminal; MoMo calls `POST /vn_pay/momo/<account_id>/ipn`; ZaloPay calls `POST /vn_pay/zalopay/<account_id>/callback`, given with each order; ShopeePay calls `POST /vn_pay/shopeepay/<account_id>/webhook`); the call is authenticated (signature for all but two: SePay sends an API key, and the ShopeePay callback is not trusted, it only triggers a signed status call) and the intent becomes `paid` (or `mismatch` if the amount differs).
3. The server notifies the POS (`pos.config._notify`), the POS reads the state and completes the payment line. The POS also polls every 3 s, and a cron (every 2 min) queries the provider for intents whose webhook never arrived (SePay and Casso need the optional API token/key for this).

Counter behaviour: the QR is also shown on the customer display (`qrPaymentData`); *Check payment status* asks the provider immediately; a reload (F5) re-attaches to the same intent through the payment line uuid (no second QR, no second charge); money arriving after cancel/expiry becomes `mismatch` and the cashier gets an alert with the order reference. Amounts are integer VND.

Safety rules (design review #2):

- A QR line cannot be forced done in the POS (`isForceDoneAllowed` is false), and `pos.order.action_pos_order_paid` refuses an order whose positive `vn_qr` line has no `paid` intent for that exact line uuid and amount. Negative (refund) lines go through the provider when the adapter has a refund API (VNPay, MoMo, ZaloPay: `vn.payment.refund`, written and committed before the provider is called), else the cashier confirms a manual transfer.
- Intent states change under a row lock and only from `pending`: `pending -> paid | mismatch | cancelled | expired`. A concurrent cancel cannot overwrite a paid intent. Money that arrives after the intent was closed becomes `mismatch`; a second provider transaction on the same link becomes a separate `mismatch` row (`<ref>#<txn>`); replays of a transaction change nothing.
- The cron also re-queries `cancelled`/`expired` intents (every 6 h, for 3 days) so a lost webhook cannot hide a payment.

Provider keys are stored on `vn.payment.account` (system group only) and never sent to the POS.

## Setup (per store)

1. At the provider (exact steps in each adapter's README): PayOS: create a payment channel, note client ID, API key, checksum key. SePay and Casso: link the bank account and add a webhook. VNPay, MoMo, ZaloPay, ShopeePay: get the merchant credentials.
2. *Point of Sale > Configuration > VN QR Receiving Accounts*: create an account, fill the keys. PayOS: **Register Webhook** (needs a public HTTPS `web.base.url`). SePay, Casso, VNPay and ShopeePay: copy the Webhook/IPN URL into the provider. MoMo and ZaloPay: nothing to register, the URL travels with every request.
3. On the payment method: *Integrate with* = Vietnam QR, pick the receiving account. Journal type must be bank. POS currency must be VND.

With several databases on one Odoo, set `--db-filter` (or a `dbfilter` per domain): the webhook route is `auth='public'` and cannot choose a database.

## Status

Real tests on staging (Odoo 19 Enterprise, small amounts of 2.000đ; the providers have no usable sandbox except SePay Test Mode):

| Module | Tested | Not tested yet |
| --- | --- | --- |
| `pos_payment_vn_payos` | Real payment, 2026-11-05 | Cancel/expiry/short/late/replay edge cases (not a release blocker) |
| `pos_payment_vn_sepay` | SePay Test Mode: webhook and API polling, 2026-11-07 | Real VietinBank transfer |
| `pos_payment_vn_casso` | Real payment (Webhook V2, VietinBank), 2026-11-09 | API key polling, other banks, edge cases |
| `payment_vn_payos` | Real payment through a portal payment link, 2026-11-09 | `website_sale` checkout, own webhook channel, cancel/expiry |
| `payment_vn_sepay` | SePay Test Mode: webhook and API polling, 2026-11-09 | `website_sale` checkout, real VietinBank transfer, cancel/expiry |
| `payment_vn_casso` | Real payment through a portal link and through `website_sale` checkout, 2026-11-10 | Cancel/expiry (24 h), wrong amount |
| `pos_payment_vn_vnpay` | Automated tests only (signatures checked against `openssl` vectors) | Everything against VNPay (the sandbox terminal answered "not approved") |
| `payment_vn_vnpay` | Real VNPay terminal, 2026-11-10: portal link paid, payment cancelled on the VNPay page | IPN delivery, `querydr` fallback, expiry, wrong amount, `website_sale` checkout |
| `pos_payment_vn_momo`, `payment_vn_momo` | Automated tests only (signatures checked against `openssl` vectors) | Everything against the MoMo sandbox / a real payment |
| `pos_payment_vn_zalopay` | ZaloPay sandbox, 2026-11-11: real QR payment from the sandbox app (2,000 VND); unit tests with independent HMAC vectors | Refund (the sandbox app got HTTP 403 on `/v2/refund`), callback alone without the POS poll, QR cancelled then paid, promotion amount |
| `payment_vn_zalopay` | ZaloPay sandbox, 2026-11-11: real portal payment closed by the callback (2,000 VND); unit tests with independent HMAC vectors | Refund (same 403), `website_sale` checkout, the return page alone, promotion amount |
| `pos_payment_vn_shopeepay`, `payment_vn_shopeepay` | Local unit tests only (ShopeePay gives credentials only after an NDA and a commercial agreement) | Everything against a real ShopeePay account. Both manifests are `installable: False` until a real transaction has run |

- Refunds are automatic through VNPay, MoMo and ZaloPay (POS and website; none of them is confirmed against a real gateway yet, and the ZaloPay sandbox app got HTTP 403 on `/v2/refund`); PayOS, SePay and Casso are bank transfers with no refund API here, so their refunds stay manual (transfer back, then record it in the POS or in Odoo with a reason).
- Electronic invoices use the standard `l10n_vn_edi_viettel_pos`; nothing is added here.

## Odoo Apps

The payment modules are `OPL-1`. Pricing (volume first): `pos_payment_vn_base` is free (no `price` in the manifest), each provider adapter is 29 EUR (`pos_payment_vn_payos`, `pos_payment_vn_sepay`, `pos_payment_vn_casso`, `pos_payment_vn_vnpay`, `pos_payment_vn_momo`, `pos_payment_vn_zalopay`, `pos_payment_vn_shopeepay`), so a one-provider customer pays 29 EUR. `payment_vn_payos`, `payment_vn_sepay`, `payment_vn_casso`, `payment_vn_vnpay`, `payment_vn_momo`, `payment_vn_zalopay` and `payment_vn_shopeepay` (website, portal and invoice links; depend on `payment`, `payment_vn_sepay` and `payment_vn_casso` also on the free `l10n_vn_bank_list`) are also 29 EUR. The store adds the price of a module's dependencies to its own, so never put a price on `pos_payment_vn_base` again without repricing the adapters. Author M4X Solutions. `l10n_vn_bank_list` is free and `LGPL-3` (a funnel to the paid modules). The store reads the manifest, `static/description/` (`icon.png`, `banner.png`, `index.html`) and the `19.0` branch of this repository, so a manifest error unpublishes every module in it. Keep module names and descriptions in English.

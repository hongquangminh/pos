# Test status

Moved out of the root `README.md`: what has run against a real account or a sandbox. Update it when a payment goes end to end through a module (and remove the Beta label then, see `CLAUDE.md`).

Real tests on staging (Odoo 19 Enterprise, small amounts of 2.000đ; the providers have no usable sandbox except SePay Test Mode):

| Module | Tested | Not tested yet |
| --- | --- | --- |
| `pos_payment_vn_payos` | Real payment, 2026-11-05 | Cancel/expiry/short/late/replay edge cases (not a release blocker) |
| `pos_payment_vn_sepay` | SePay Test Mode: webhook and API polling, 2026-11-07 | Real VietinBank transfer |
| `pos_payment_vn_casso` | Real payment (Webhook V2, VietinBank), 2026-11-09 | API key polling, other banks, edge cases |
| `payment_vn_payos` | Real payment through a portal payment link, 2026-11-09 | `website_sale` checkout, own webhook channel, cancel/expiry |
| `payment_vn_sepay` | SePay Test Mode: webhook and API polling, 2026-11-09 | `website_sale` checkout, real VietinBank transfer, cancel/expiry |
| `payment_vn_casso` | Real payment through a portal link and through `website_sale` checkout, 2026-11-10 | Cancel/expiry (24 h), wrong amount |
| `pos_payment_vn_vnpay` | Real 2,000 VND payment on a production terminal, 2026-11-13 | IPN delivery, `querydr` fallback, expiry, wrong amount, refund |
| `payment_vn_vnpay` | Real VNPay terminal, 2026-11-10: portal link paid, payment cancelled on the VNPay page | IPN delivery, `querydr` fallback, expiry, wrong amount, `website_sale` checkout |
| `pos_payment_vn_momo`, `payment_vn_momo` | Automated tests only (signatures checked against `openssl` vectors) | Everything against the MoMo sandbox / a real payment |
| `pos_payment_vn_zalopay` | ZaloPay sandbox, 2026-11-11: real QR payment from the sandbox app (2,000 VND); unit tests with independent HMAC vectors | Refund (the sandbox app got HTTP 403 on `/v2/refund`), callback alone without the POS poll, QR cancelled then paid, promotion amount |
| `payment_vn_zalopay` | ZaloPay sandbox, 2026-11-11: real portal payment closed by the callback (2,000 VND); unit tests with independent HMAC vectors | Refund (same 403), `website_sale` checkout, the return page alone, promotion amount |

- ShopeePay (`pos_payment_vn_shopeepay`, `payment_vn_shopeepay`) is not on `19.0`: ShopeePay gives credentials only after an NDA and a commercial agreement, so the modules were never run against a real account. They are kept, `installable: False`, on the `19.0-shopeepay` branch until a real transaction has run.
- Refunds are automatic through VNPay, MoMo and ZaloPay (POS and website; none of them is confirmed against a real gateway yet, and the ZaloPay sandbox app got HTTP 403 on `/v2/refund`); PayOS, SePay and Casso are bank transfers with no refund API here, so their refunds stay manual: the cashier transfers back and confirms in the POS, which records the confirmation (QR Refunds, *Done by hand*, and a note on the original order); on the website, the refund is registered in Odoo's accounting.
- Electronic invoices use the standard `l10n_vn_edi_viettel_pos`; nothing is added here.

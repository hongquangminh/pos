# POS VN QR Pay: PayOS (`pos_payment_vn_payos`)

PayOS adapter for POS Vietnam QR Pay: the customer scans a QR in the POS, PayOS confirms the transfer by webhook.

- Version: 19.0.1.2.3 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. In your PayOS dashboard create a payment channel and note the **client ID**, **API key** and **checksum key**.
2. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **PayOS** and fill in the three keys.
3. Press **Register Webhook** (needs a public HTTPS `web.base.url`). PayOS then calls `/vn_pay/payos/<account_id>/webhook`; the signature is verified with the account's checksum key.
   Then press **Check Connection**: it creates a 2.000 VND test link signed with the checksum key and cancels it at once (nothing is paid), which tests Client ID, API key and checksum key. PayOS shows the cancelled test link in its dashboard.
4. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

Payment links last 15 minutes. If a webhook is lost, a cron asks PayOS for the status.

## Data sent to PayOS

From your Odoo server: the amount in VND, a generated order code, a short description and your POS URL for the return and cancel links. No customer personal data. Webhook payloads are stored on the payment record for audit.

## Before you go live

PayOS has no sandbox, so test with a small real amount on a separate receiving account (check your channel's minimum amount; it was 2.000 VND on the channel we tested). Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Refunds are manual.

## Known issues (unconfirmed PayOS behaviour)

Tested on a real PayOS channel on 2026-11-05 (2.000 VND): the webhook closed the QR dialog and the payload matched the code. Cancel, expiry, short or late payment and replay edge cases were not run.

Three points of the PayOS behaviour are not documented by PayOS and are not confirmed yet. We are asking PayOS support; until there is an answer, the module is built to stay safe in either case:

1. **Is `data.reference` unique per transaction?** The module uses it (or `paymentLinkId` when it is empty) as the idempotency key of a payment: a second webhook carrying a reference already recorded on the same receiving account is treated as a replay and changes nothing. If PayOS ever reused one reference for two different transfers, the second transfer would be ignored instead of being flagged as `mismatch`. It was unique on every real payment tested; if you see money received in PayOS that Odoo did not record, compare the two references.
2. **Does PayOS retry a webhook that failed?** Unknown. If it does not, a lost webhook (Odoo down, network error) is not re-sent. The polling fallback covers it: a cron asks PayOS every 2 minutes for pending payments (and re-checks cancelled or expired ones for 3 days), and the cashier can press **Check payment status** at once. Until the cron runs, the POS dialog stays on the QR even though the customer has paid.
3. **Can one payment link be paid in two parts?** Not confirmed. On 2026-11-11 the QR and the link were opened in one bank app and one e-wallet: both lock the amount, so a customer who scans the QR cannot underpay. A manual transfer to the account number with a typed amount was not tested. If PayOS accepts it and the module reads the link before the webhooks arrive (cron or **Check payment status**), the intent closes as `paid` and each later webhook, carrying its own transaction id and a smaller amount, is recorded as an extra `mismatch` row that alerts the cashier although the order is fully paid. No money is lost or wrongly confirmed; check the amounts in the PayOS dashboard.

## Disclaimer

This product is developed by a third party and is not an official product of payOS.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của payOS.

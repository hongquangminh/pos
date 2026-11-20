# POS VN QR Pay: ZaloPay (`pos_payment_vn_zalopay`)

ZaloPay adapter for POS Vietnam QR Pay: the cashier shows a NAPAS VietQR (also on the customer display); the customer scans it with the ZaloPay app or any banking app. ZaloPay confirms by callback.

- Version: 19.0.1.3.3 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it differs from the transfer-QR adapters (SePay, Casso)

ZaloPay is a payment gateway: for each payment Odoo creates an order through the ZaloPay API (`/v2/create`) and ZaloPay returns the QR (`qr_code`, a NAPAS VietQR the customer pays in ZaloPay or a banking app). The money goes to ZaloPay's merchant account, not straight to your bank account.

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. Get a ZaloPay merchant account. **Sandbox:** ask ZaloPay (your business contact, or the integration chat group) for a sandbox account: **App ID**, **Key 1**, **Key 2**. **Production:** register at https://mc.zalopay.vn/user-register; after ZaloPay's checks they give you the production values.
2. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **ZaloPay**, fill in the three values and keep **ZaloPay Sandbox** ticked until ZaloPay gives you the production account.
3. The **Webhook URL** shown on the account (`<web.base.url>/vn_pay/zalopay/<account id>/callback`) is sent with every order as its callback URL, so nothing has to be registered. It must be public HTTPS in production.
3b. Press **Check Connection**: it queries an order that does not exist, so a wrong App ID, Key 1 or Sandbox switch is refused before the first customer. Key 2 only signs the callback: only a real payment proves it.
4. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

One account per store (or per ZaloPay app): the callback URL carries the account id, so several stores can share one Odoo.

Orders last 15 minutes. If the callback is lost, a cron (`/v2/query`, every 2 minutes) records the payment, and the cashier can press **Check payment status** at once.

## Cancel

ZaloPay has no API to cancel an order. When the cashier cancels, the intent is closed in Odoo and the order expires by itself after 15 minutes. A customer who still pays that QR in the meantime is recorded as a `mismatch` and the cashier is alerted, as for any late payment.

## Data sent to ZaloPay

From your Odoo server: the amount in dong, a generated reference, an order text without accents (`Thanh toan POS <order>`), the callback URL of your Odoo. The `app_user` is the fixed text `pos`. No customer data.

## Before you go live

- Refunds: a POS refund line on a ZaloPay method sends `/v2/refund` (full or partial, from the paid QR of the original order). ZaloPay only confirms it received the request: the refund stays pending until `/v2/query_refund` (polled every 10 minutes) says success. A refusal lets the cashier transfer by hand. ZaloPay can refuse a partial refund on some payment sources.
- ZaloPay's integration process ends with a check by ZaloPay QC in the sandbox and a few real transactions in production.

## Known issues (unconfirmed ZaloPay behaviour)

- **Tested on the ZaloPay sandbox (2026-11-11):** Create Order and Query Order, and a real 2,000 VND POS payment: the ZaloPay sandbox app scanned the QR (the `order_url`), the intent became `paid` and the POS order was paid. Not tested yet: whether the callback alone (without the POS poll) closes the intent in the POS, paying a QR cancelled in the POS, a payment with a ZaloPay promotion.
- **Refunds are not confirmed.** A POS refund line reached `/v2/refund`, but the sandbox app answered HTTP 403 (an HTML "Permission Denied" page; Create and Query on the same host worked), so the refund stayed `pending` and ZaloPay never recorded it (`/v2/query_refund` answered -101). The refund permission may have to be enabled by ZaloPay for your app (maybe a server IP to register too). Ask ZaloPay before relying on automatic refunds.
- If your account has no NAPAS VietQR product, Create Order returns no `qr_code`; the QR then holds the `order_url`, which opens in the ZaloPay app only.
- The callback `amount` is assumed to be the order amount even when the customer used a ZaloPay promotion; if ZaloPay sends the net amount, such a payment is recorded as a `mismatch` for the cashier to check.
- Query Order never closes an intent as cancelled (a failed card can be retried on the same order); the base cron expires it after 30 minutes.

## Disclaimer

This product is developed by a third party and is not an official product of Zalopay.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của Zalopay.

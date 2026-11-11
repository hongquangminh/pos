# POS VN QR Pay: ShopeePay (`pos_payment_vn_shopeepay`)

ShopeePay adapter for POS Vietnam QR Pay: the cashier shows a dynamic QR (Merchant Presented Mode) on the POS and on the customer display, the customer scans it from the **ShopeePay app** and pays with the ShopeePay wallet, a linked bank account or a card. ShopeePay confirms by callback, and Odoo reads the result with a signed status call.

- Version: 19.0.1.0.0 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`)
- Support: minhhong.erp@gmail.com

## Status: Beta, untested against ShopeePay

ShopeePay Vietnam gives credentials only after an NDA and a commercial agreement, and has no public sandbox. This module follows the public pages of https://product.shopeepay.com (Get Started, Merchant Presented Mode, Notify Transaction Status, Common Objects). Test it on your sandbox account first (see *Before you go live*).

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. Sign the merchant agreement with ShopeePay. ShopeePay gives you a **Client ID**, a **Secret Key**, a **Merchant ID** (`merchant_ext_id`) and a **Store ID** (`store_ext_id`), and the sandbox (UAT) environment.
2. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **ShopeePay**, fill in the four values and keep **Sandbox** ticked until ShopeePay enables production.
3. Give ShopeePay the **Webhook URL** shown on the account as the callback URL of the merchant (`<web.base.url>/vn_pay/shopeepay/<account id>/webhook`, public HTTPS).
4. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

The QR lasts 15 minutes. If the callback is lost, a cron (every 2 minutes, *Check Transaction Status*) records the payment, and the cashier can press **Check payment status** at once.

## How the payment is confirmed

The callback body is not trusted: it only tells Odoo which payment to look at, and Odoo asks ShopeePay (a request signed with your secret key) for the result. A forged callback cannot mark a payment as paid. The amount is checked against the intent: a different amount becomes a `mismatch` and the cashier is alerted.

## Cancel

Cancelling in the POS invalidates the QR at ShopeePay (*Invalidate QR*). If ShopeePay refuses (the customer paid, or the QR expired), Odoo reads the status and keeps the payment when the customer paid.

## Data sent to ShopeePay

The amount (in hundredths of a dong, as ShopeePay requires), a generated payment reference (`P` + millisecond clock), your merchant and store IDs. No customer personal data.

## Before you go live

- The sandbox and production hosts are the defaults of the module (`api.uat.wallet.airpay.vn`, `api.wallet.airpay.vn`), derived from the pattern on ShopeePay's *Get Started* page. Put the addresses ShopeePay gives you in the *API URL* field of the account if they differ.
- Run the full flow in the sandbox (create, scan, callback, cancel, expiry) and then once in production with a small amount.
- Refunds are manual (refund from the ShopeePay merchant portal, then record it in the POS with a reason).

## Known issues (unconfirmed ShopeePay behaviour)

- Header names: the *Get Started* page uses `X-Airpay-ClientId` and `X-Airpay-Req-H`; the Checkout (gateway) page calls the same values `client_id` and `signature`. The module sends the first pair.
- The signature is HMAC-SHA256 of the raw body, Base64 (the code samples on the page). The prose of the page also says "SHA-256" without HMAC.
- The callback signature (header name and string to sign) is not documented publicly, so it is not verified (see above: the status call is the authentication). The response signature is not checked either.
- The answer to the callback is `{"errcode": 0}` with HTTP 200; the page does not state the HTTP status.
- A transaction status `4` (failed) closes the intent as cancelled; if the customer pays again on the same QR the payment still arrives, and is recorded as a `mismatch` for the cashier.

## Not installable yet

The manifest has `'installable': False`: there is no ShopeePay sandbox that can be configured, so the module has never run against ShopeePay. Odoo ignores it (no Apps entry, no install) until one real transaction has run and `installable` is set back to `True`.

## Disclaimer

This product is developed by a third party and is not an official product of ShopeePay or Shopee.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của ShopeePay hay Shopee.

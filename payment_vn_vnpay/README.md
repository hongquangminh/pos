# Payment Provider: VNPay (`payment_vn_vnpay`)

VNPay as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer is sent to the VNPay payment page and chooses there: VNPAY-QR from a banking app, domestic card / bank account, international card or the VNPay app.

- Version: 20.0.1.1.11 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends only on `payment`. Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com
- User guide (setup, test, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## Configure

1. Get a terminal from VNPay: the **TmnCode** and the **HashSecret**. For tests, register on the VNPay sandbox (https://sandbox.vnpayment.vn/devreg): the activation email carries both, the merchant portal address (https://sandbox.vnpayment.vn/merchantv2) and a test card.
2. In Odoo: *Accounting > Configuration > Payment Providers > VNPay*, fill in the two values, set the state to **Test** (sandbox) or **Enabled** (production) and **Published**. Enable the currency VND.
3. Give VNPay the **VNPay IPN URL** shown on the provider (`<web.base.url>/payment/vnpay/ipn`; sandbox: merchant portal > Account information > edit the terminal; production: ask VNPay). It must be public HTTPS.
4. Accounting: pick the bank journal on the provider (*Configuration* tab) as for any provider.

VNPay keeps **one** IPN URL per terminal: use a terminal of its own, not the one registered for the POS app. Even if the IPN never reaches Odoo, orders are confirmed when the customer comes back from VNPay (the return URL is signed), and by a cron (every 5 minutes) that asks VNPay about payments still pending.

Test card of the VNPay sandbox: bank NCB, card 9704198526191432198, name NGUYEN VAN A, issued 07/15, OTP 123456.

## How it works

1. Checkout creates a transaction; Odoo signs a payment request (HMAC-SHA512 with the HashSecret; reference = microsecond clock, amount in dong x100, payment window 30 minutes) and posts the customer to the VNPay page.
2. The customer pays. VNPay calls the IPN and redirects the customer to `/payment/vnpay/return`. Both carry a signed query string: only a correct signature is believed.
3. Response code `00` confirms the transaction (and so the order or invoice payment); `24` (customer cancelled) and `11` (window elapsed) cancel it; any other code puts it in **error**. A paid amount different from the transaction amount puts the transaction in **error** instead of confirming the order.
4. The IPN is answered the way VNPay expects (`RspCode` 00 ok, 01 unknown order, 02 already confirmed, 04 wrong amount, 97 bad signature), so VNPay stops retrying only when it should.
5. The cron asks VNPay (`querydr`) about pending payments, and cancels the ones nobody paid after the window.

## Data sent to VNPay

From the customer's browser, to VNPay: the amount in dong, a generated reference, the Odoo reference without accents (`vnp_OrderInfo`), the language, the return URL of your website, the customer's IP address (required by VNPay). No customer name, email or address.

## Before you go live

- The production payment and API addresses are the defaults of the module (`pay.vnpay.vn`); VNPay gives yours in the go-live email. Put them in the *Payment URL* / *API URL* fields of the provider if they differ.
- Refunds: the **Refund** button of the transaction (and the refund wizard of an invoice payment) sends VNPay's `refund` command (full `02` or partial `03`, `vnp_TransactionNo` `0`, signed with the Hash Secret). Response code `00` confirms the refund; the money reaches the customer when VNPay and the bank process it (status 05/06). Refunding needs the VNPay refund service enabled on your terminal; if VNPay refuses, the refund transaction shows its message and nothing is refunded. If VNPay does not answer at all (timeout, HTTP 5xx) the outcome is unknown: the refund stays **pending**, never **error**, so check the VNPay portal before refunding again.

## Known issues (unconfirmed VNPay behaviour)

- Tested on a real VNPay terminal (2026-11-10, 2.000 VND): a sales order paid through its portal link ended as *Done* with its payment posted, and a payment cancelled on the VNPay page ended as *Cancelled* (code 24). Not yet tested: IPN delivery, the `querydr` fallback, expiry, wrong amount, the `website_sale` checkout. The VNPay sandbox could not be used (its terminal answered "not approved").
- A payment VNPay flags as suspicious (response code `07`) stays **pending** until you accept it in the merchant portal; whether VNPay then sends a new IPN is not documented.
- Only the customer-side flow is covered; the sandbox cannot confirm how the production hosts answer `querydr`.

## Disclaimer

This product is developed by a third party and is not an official product of VNPAY.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của VNPAY.

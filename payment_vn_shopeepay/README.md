# Payment Provider: ShopeePay (`payment_vn_shopeepay`)

ShopeePay as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer is sent to the ShopeePay Checkout page (ShopeePay Checkout, `POST /v1/checkout`) and pays there with the ShopeePay wallet, SPayLater, a card or a bank transfer, as enabled on your merchant account.

- Version: 19.0.1.0.0 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends only on `payment`. Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com

## Status: Beta, untested against ShopeePay

ShopeePay Vietnam gives credentials only after an NDA and a commercial agreement, and has no public sandbox. This module follows the public pages of https://product.shopeepay.com (Get Started, ShopeePay Payment Gateway). Test it on your sandbox account first.

## Configure

1. Sign the merchant agreement with ShopeePay. ShopeePay gives you a **Client ID**, a **Secret Key**, a **Merchant ID** (`merchant_ext_id`) and a **Store ID** (`store_ext_id`), and the sandbox (UAT) environment.
2. In Odoo: *Accounting > Configuration > Payment Providers > ShopeePay*, fill in the four values, set the state to **Test** (sandbox) or **Enabled** (production) and **Published**. Enable the currency VND.
3. Give ShopeePay the **Callback URL** shown on the provider (`<web.base.url>/payment/shopeepay/webhook`, public HTTPS) when it asks for the callback of your merchant.
4. Accounting: pick the bank journal on the provider (*Configuration* tab) as for any provider.

Even if the callback never reaches Odoo, orders are confirmed when the customer comes back from ShopeePay (Odoo asks ShopeePay for the session status) and by a cron (every 5 minutes) that asks ShopeePay about payments still pending.

## How it works

1. Checkout creates a transaction; Odoo creates a ShopeePay checkout session (`reference_id` = the Odoo transaction reference, amount in dong x100, validity 30 minutes) and sends the customer to its `checkout_url`.
2. The customer pays. ShopeePay calls the callback and redirects the customer to `/payment/shopeepay/return`. Neither is trusted: they only tell Odoo which transaction to check, and Odoo reads the status with a signed `GET /v1/checkout/{checkout_id}` call. A forged call can cost one API request, never confirm a payment.
3. `Successful` / `Settled` confirms the transaction (and so the order or invoice payment); `Expired` / `Cancelled` cancel it; `Active` keeps it pending; any other status puts it in **error**. A payment that arrives after a cancel still counts.
4. The cron asks ShopeePay about pending payments, so an abandoned tab or a lost callback is closed within minutes.

## Data sent to ShopeePay

From your Odoo server: the amount in hundredths of a dong, the Odoo transaction reference, your merchant and store IDs, the return URL of your website. No customer name, email or address.

## Before you go live

- The sandbox and production hosts are the defaults of the module (`api.gw.uat.airpay.vn`, `api.gw.airpay.vn`), derived from the pattern on ShopeePay's *Get Started* page. Put the address ShopeePay gives you in the *API URL* field of the provider if it differs.
- Run the full flow in the sandbox (pay, cancel, expiry) and then once in production with a small amount.
- Refunds are manual (refund from the ShopeePay merchant portal, then register it in Odoo).

## Known issues (unconfirmed ShopeePay behaviour)

- Header names: the *Get Started* page uses `X-Airpay-ClientId` and `X-Airpay-Req-H`; the Checkout page calls the same values `client_id` and `signature`. The module sends the first pair.
- The signature is HMAC-SHA256 of the raw body, Base64 (the code samples on the page). The prose of the page also says "SHA-256" without HMAC. How a body-less request (the status `GET`) is signed is not documented: the empty string is signed.
- The Checkout callback has no published payload or signature rule. The module accepts any JSON that carries `reference_id` or `checkout_id` (top level or inside `data`), does not verify its signature, and answers `{"errcode": 0}` with HTTP 200.
- The status answer has no documented amount field, so the amount is not compared on confirmation: it is the one of the signed Create Checkout request.
- Status names (`Active`, `Successful`, `Settled`, `Expired`, `Cancelled`) are compared case-insensitively.

## Not installable yet

The manifest has `'installable': False`: there is no ShopeePay sandbox that can be configured, so the module has never run against ShopeePay. Odoo ignores it (no Apps entry, no install) until one real transaction has run and `installable` is set back to `True`.

## Disclaimer

This product is developed by a third party and is not an official product of ShopeePay or Shopee.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của ShopeePay hay Shopee.

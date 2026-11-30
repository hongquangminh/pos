# Payment Provider: ZaloPay (`payment_vn_zalopay`)

ZaloPay as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer is sent to the ZaloPay payment gateway and pays there with the ZaloPay app, a NAPAS VietQR in any banking app, an ATM / bank account or a card (the methods depend on your ZaloPay contract).

- Version: 19.0.1.1.10 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends only on `payment`. Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com
- User guide (setup, test, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## Configure

1. Get a ZaloPay merchant account. **Sandbox:** ask ZaloPay (your business contact, or the integration chat group) for a sandbox account; they give you an **App ID**, **Key 1** and **Key 2** and a sandbox ZaloPay app to pay with. **Production:** register at https://mc.zalopay.vn/user-register; after ZaloPay's checks they give you the production App ID and keys. Sandbox and production credentials are different.
2. In Odoo: *Accounting > Configuration > Payment Providers > ZaloPay*, fill in App ID, Key 1 and Key 2, set the state to **Test** (sandbox, `sb-openapi.zalopay.vn`) or **Enabled** (production, `openapi.zalopay.vn`) and **Published**. Enable the currency VND.
3. The **Callback URL** shown on the provider (`<web.base.url>/payment/zalopay/callback`) is sent with every order, so nothing has to be registered for it to work. You can also set it as the app's callback URL in the ZaloPay Merchant Portal. It must be public HTTPS in production.
4. Accounting: pick the bank journal on the provider (*Configuration* tab) as for any provider.

Even if the callback never reaches Odoo, orders are confirmed when the customer comes back from ZaloPay (the redirect carries a `checksum`; Odoo then asks the ZaloPay API), and by a cron (every 5 minutes) that asks ZaloPay about orders still pending.

## How it works

1. Checkout creates a transaction; Odoo sends a Create Order request (`/v2/create`, `mac` = HMAC-SHA256 with Key 1; `app_trans_id` = `yymmdd` in GMT+7 + microsecond clock; amount in dong) and posts the customer to the returned `order_url`. The order lives 15 minutes.
2. The customer pays on the ZaloPay gateway. ZaloPay calls the callback and redirects the customer to `/payment/zalopay/return`.
3. The callback is believed only when its `mac` (HMAC-SHA256 of `data` with Key 2) is correct and its `app_id` is yours. It is answered `return_code` 1; anything else (a bad `mac` gets -1) makes ZaloPay retry.
4. A paid order confirms the transaction (and so the order or invoice payment). A paid amount different from the transaction amount puts the transaction in **error** instead of confirming the order.
5. The return page and the cron ask ZaloPay (`/v2/query`) for the status. A "failed" or "processing" answer keeps the transaction pending (the customer may retry a card on the same order); the cron cancels what nobody paid after the 15 minutes.

## Data sent to ZaloPay

From your Odoo server to ZaloPay: the amount in dong, a generated reference, the Odoo reference without accents as the order description, the return and callback URLs of your website. The `app_user` is the fixed text `odoo`. No customer name, email, phone or address.

## Before you go live

- Refunds: the **Refund** button of the transaction (and the refund wizard of an invoice payment) calls ZaloPay's `/v2/refund` (full or partial; `m_refund_id` = `yymmdd_<app_id>_<unique>`). ZaloPay only confirms that it received the request, so the refund transaction is **pending** until the cron (every 5 minutes) sees `/v2/query_refund` answer *success*; a refused request is an **error** with ZaloPay's message. A request ZaloPay does not answer (timeout, HTTP 5xx) also stays **pending**: the cron asks ZaloPay whether the refund exists. A refund ZaloPay never finishes stays pending: check it in the Merchant Portal. ZaloPay refuses a partial refund on some payment sources (`NOT_SUPPORT_PARTIAL_REFUND`).
- ZaloPay's integration process ends with a check by ZaloPay QC in the sandbox and a few real transactions in production before it enables your production account.

## Known issues (unconfirmed ZaloPay behaviour)

- **Tested on the ZaloPay sandbox (2026-11-11):** Create Order and Query Order, and a real 2,000 VND payment of a portal link with the sandbox app, closed by ZaloPay's callback (`mac` with Key 2, `return_code` 1 answer, amount check). An order abandoned on the gateway stays "processing" at ZaloPay (Query Order `return_code` 3) and the cron cancels it. Not tested yet: `website_sale` checkout, the signed return page on its own, a payment with a ZaloPay promotion.
- **Refunds are not confirmed.** The refund calls follow ZaloPay's published specification (`/v2/refund`, `/v2/query_refund`, HMAC-SHA256 with Key 1). The sandbox app used for the tests answered `/v2/refund` with HTTP 403 (an HTML "Permission Denied" page; `/v2/create` and `/v2/query` on the same host worked), so the refund permission may have to be enabled by ZaloPay for your app (maybe a server IP to register too). Ask ZaloPay before relying on automatic refunds.
- Whether the Create Order `bank_code` may be empty on every account, and which methods the gateway then shows, depends on the contract.
- The callback `amount` is assumed to be the order amount even when the customer used a ZaloPay promotion (`discount_amount`); if ZaloPay sends the net amount instead, such payments end in **error** for a person to check.
- What status Query Order gives for an order nobody paid after 15 minutes is not documented: it is treated like "processing" and the cron cancels the transaction.

## Disclaimer

This product is developed by a third party and is not an official product of Zalopay.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của Zalopay.

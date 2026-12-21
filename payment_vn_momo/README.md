# Payment Provider: MoMo (Beta) (`payment_vn_momo`)

MoMo as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer is sent to the MoMo payment page and pays from the MoMo e-wallet (QR scanned with the MoMo app on a computer, or the app opened by the page on a phone).

- Version: 19.0.1.2.11 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends only on `payment`. Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com
- User guide (setup, test, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## Configure

1. Get a merchant account from MoMo: **Partner Code**, **Access Key**, **Secret Key** (MoMo for Business, https://business.momo.vn). For tests the MoMo sandbox needs no account: MoMo publishes shared test credentials in its sample code (https://github.com/momo-wallet/payment: `partnerCode` `MOMO`, see the `captureWallet` sample of any language), and payments are made with the **MoMo test app** (not the production app) listed in the MoMo developer documentation.
2. In Odoo: *Accounting > Configuration > Payment Providers > MoMo*, fill in the three values, set the state to **Test** (sandbox, `test-payment.momo.vn`) or **Enabled** (production, `payment.momo.vn`) and **Published**. Enable the currency VND.
3. Nothing to register at MoMo: the **MoMo IPN URL** shown on the provider (`<web.base.url>/payment/momo/ipn`, public HTTPS) is sent to MoMo with every payment request.
4. Accounting: pick the bank journal on the provider (*Configuration* tab) as for any provider.

The POS adapter (`pos_payment_vn_momo`) sends its own IPN URL per request too, so the website and the POS can share one MoMo partner code without conflict.

## How it works

1. Checkout creates a transaction; Odoo calls `POST /v2/gateway/api/create` (`requestType` `captureWallet`, HMAC-SHA256 signature; order id = microsecond clock; amount in whole dong) and posts the customer to the returned `payUrl`.
2. The customer pays. MoMo calls the IPN (`POST`, JSON) and redirects the customer to `/payment/momo/return`. Both carry a signature: only a correct one is believed (checked with the keys of the provider that created the payment, and the partner code must match).
3. `resultCode` 0 confirms the transaction (and so the order or invoice payment); 1003 / 1005 / 1006 (cancelled / expired / refused by the customer) cancel it; 1000, 7000, 7002 and 9000 keep it pending; any other code puts it in **error**. A paid amount different from the transaction amount puts the transaction in **error** instead of confirming the order.
4. The IPN is acknowledged with HTTP 204, as MoMo expects; a bad signature gets 400.
5. A cron (every 5 minutes) asks MoMo (`/v2/gateway/api/query`) about pending payments, and cancels the ones nobody paid after 60 minutes. A payment that arrives after a cancel still counts.

## Data sent to MoMo

From your server to MoMo: the amount in dong, a generated order id, the Odoo reference without accents (`orderInfo`), the language, the return and IPN URLs of your website. From the customer's browser: nothing but the redirect to MoMo. No customer name, email or address.

## Before you go live

- Refunds: the **Refund** button of the transaction (and the refund wizard of an invoice payment) calls MoMo's refund API (`/v2/gateway/api/refund`, full or partial, minimum 1,000 VND). MoMo answers at once: `resultCode` 0 confirms the refund, 7000 / 7002 keep it pending (check it in the MoMo portal: the module does not poll the refund query API), anything else puts the refund transaction in **error** with MoMo's message and nothing is refunded. If MoMo does not answer at all (timeout, HTTP 5xx) the outcome is unknown: the refund stays **pending**, never **error**, so check the MoMo portal before refunding again.
- The payment page of MoMo expires by itself (MoMo's default lifetime; the module does not set `orderExpireTime`).

## Known issues (unconfirmed MoMo behaviour)

- Not yet tested against the MoMo sandbox or a production account: the signatures and the message fields follow MoMo's official sample code, the HTTP 204 acknowledgement of the IPN and the `resultCode` meanings follow the MoMo documentation as far as it could be read (the documentation site could not be fetched when this module was written). Test one payment in the sandbox before production.
- The answer of the query API carries no signature that MoMo documents: a paid answer is believed only when it names this payment (`orderId`) and your partner code, over HTTPS (a custom **MoMo API URL** must be `https://`).
- Tested only with `requestType` `captureWallet` (MoMo wallet), the default of the **Payment Type** field of the provider. `payWithATM` (domestic ATM card) and `payWithCC` (credit card) can be chosen there; MoMo must enable them for your partner code, and they are not tested yet.
- A refund that MoMo answers with `resultCode` 7000 / 7002 (in progress) stays **pending** for good: the refund query API is not polled, so someone has to check the MoMo portal and close it by hand. It waits for a real MoMo account to confirm the query API (issue #131).

## Disclaimer

This product is developed by a third party and is not an official product of MoMo.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của MoMo.

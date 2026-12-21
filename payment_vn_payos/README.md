# Payment Provider: PayOS (`payment_vn_payos`)

PayOS as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer is sent to the PayOS checkout page and pays by VietQR bank transfer.

- Version: 19.0.1.0.12 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends only on `payment`. Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com
- User guide (setup, test, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## Configure

1. In your PayOS dashboard create a payment channel and note the **client ID**, **API key** and **checksum key**.
2. In Odoo: *Accounting > Configuration > Payment Providers > PayOS*, fill in the three keys, set the state to **Enabled** (or **Test**, see below) and **Published**. Enable the currency VND.
3. Press **Register Webhook** (needs a public HTTPS `web.base.url`). PayOS then calls `/payment/payos/webhook`; the signature is verified with the checksum key of the provider that created the payment link.
4. Accounting: pick the bank journal on the provider (*Configuration* tab) as for any provider.

A PayOS channel has **one** webhook URL: use a channel of its own, not the one registered for the POS apps. Even if the webhook never reaches Odoo, orders are confirmed when the customer comes back from PayOS, and by a cron (every 5 minutes) that asks PayOS about payments still pending.

## How it works

1. Checkout creates a transaction; Odoo asks PayOS for a payment link (order code = microsecond clock, amount in whole VND, description = the last 9 letters/digits of the reference, link valid 30 minutes) and redirects the customer to it.
2. The customer pays. PayOS calls the webhook (signature checked) and redirects the customer to `/payment/payos/return`, which asks the PayOS API for the real status: the query string is never trusted, and the API's answer counts only when its signature (checksum key) is correct.
3. `PAID` confirms the transaction (and so the order or invoice payment); `CANCELLED` / `EXPIRED` cancel it. A paid amount different from the transaction amount puts the transaction in **error** instead of confirming the order.

At checkout the payment method is called **VietQR (PayOS)**, so it can be told apart from the VietQR buttons of the SePay and Casso providers when several are enabled.

## Data sent to PayOS

From your Odoo server: the amount in VND, a generated order code, a short description and the return URL of your website. No customer personal data.

## Before you go live

PayOS has no sandbox: the *Test* state uses the real API. Test with a small real amount first (check your channel's minimum amount; it was 2.000 VND on the channel we tested). Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Refunds are manual (transfer back, then register it in Odoo).

## Known issues (unconfirmed PayOS behaviour)

- Tested on a real PayOS channel (2026-11-09, 2.000 VND): a sales order paid through its portal payment link was confirmed when the customer came back from PayOS. Not yet tested: the website checkout (`website_sale`), a webhook on a channel of its own, cancel and expiry.
- **Does PayOS retry a webhook that failed?** Unknown. If not, a lost webhook is not re-sent; the return page and the 5-minute cron cover it.
- **Is the webhook `reference` unique per transaction?** This module does not rely on it: transactions are matched on the order code, and replays are harmless (a transaction already `done` stays `done`).
- Partial payments (`UNDERPAID`) and overpayments put the transaction in error; the money stays on your PayOS channel until you handle it.

## Disclaimer

This product is developed by a third party and is not an official product of payOS.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của payOS.

# Payment Provider: Casso (`payment_vn_casso`)

Casso as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer sees a VietQR page, pays by bank transfer from any Vietnamese banking app, and Casso tells Odoo when the money is in.

- Version: 20.0.1.0.11 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `payment` and the free `l10n_vn_bank_list` (Vietnam Bank List: the bank is picked from its `res.bank` records, BIC = NAPAS BIN). Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com
- User guide (setup, test, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it differs from PayOS

Casso does not create payments. It watches your bank account and reports every transfer, so:

- The QR is a **static VietQR built by this module** (bank BIN, account number, amount, memo). Nothing is sent to Casso or to a QR service to create it.
- Each payment gets a random **payment code** (prefix + 8 characters, kept in `provider_reference`). The QR pre-fills it as the transfer memo. The webhook is matched on that code, searched in Casso's `description`.
- The customer lands on a page of this module (`/payment/casso/pay/...`) with the QR, the bank details and the memo. It polls every 3 s and hands over to the standard payment status page once the transaction is confirmed. A button *I have paid, check now* asks Casso immediately (needs the optional API key).
- At checkout the payment method is called **VietQR (Casso)**, so it can be told apart from the VietQR buttons of the PayOS and SePay providers when several are enabled.

## Configure

1. In Casso (my.casso.vn), link your bank account. The module works with the account itself or with a virtual account: enter in Odoo the number you want in the QR.
2. In Odoo: *Accounting > Configuration > Payment Providers > Casso*: bank, account number, payment code prefix (default `WEB`; use another prefix than the POS app if you run both), state **Enabled** (or **Test**) and **Published**. Enable the currency VND and pick the bank journal in the *Configuration* tab. Save, then copy the **Casso Webhook URL** (`/payment/casso/webhook/<provider id>`, public HTTPS).
3. In Casso > *Kết nối > Tích hợp > Thêm tích hợp*, choose **Webhook V2** (not the old "Webhook": it uses another authentication and is not supported). URL = the Webhook URL, pick the bank account. Casso generates the **Key bảo mật**: paste it into **Webhook Secret Key** in Odoo. Turn on *Strict mode*: the module answers `{"success": true}`. Press **Gọi thử** in Casso: the sample transaction is ignored and answered `200`.
4. Optional: create an API key in Casso > *Thiết lập > Api Keys*, paste it in **Casso API Key** and press **Check API Key**. Without it a lost webhook is never recovered; with it a cron (every 5 min) and the *check now* button ask Casso for the transactions.

Casso allows several integrations on the same bank account: give the website its own Webhook V2 (own URL, own key) and keep the POS app on its own.

## Matching and safety rules

- The webhook is authenticated by the `X-Casso-Signature: t=<ms>,v1=<hex>` header: HMAC-SHA512 of `<t>.<JSON with sorted keys>` with the Key bảo mật, compared in constant time, checked against the provider named in the URL. With no key set, every webhook is rejected (HTTP 403).
- Only incoming transfers (`amount > 0`) on the configured account number (or its virtual account) are considered; everything else (outgoing transfers, other accounts, a memo without our code, the *Gọi thử* sample) is acknowledged and ignored, because Casso retries errors.
- The code is read from `description` (upper-cased, spaces and punctuation removed, because banks alter the memo).
- A transfer whose amount differs from the transaction puts it in **error** instead of confirming the order; the money stays on your bank account, handle it by hand.
- Money that arrives after the transaction was cancelled still confirms it. Replays (Casso retries, *Replay*) change nothing; a second transfer with the same code is ignored (check your Casso transaction list).
- A pending payment nobody paid is cancelled after 24 hours by the cron.
- The access token of the QR page (HMAC of the transaction id, reference and amount) is required to open the page and its state route.
- Casso retries a failed webhook for 24 hours (up to 17 times), then pauses the integration (*Tạm dừng*): replay the held events from the Casso screen after fixing the cause.

## Data sent to Casso

Only with an API key: your Odoo server calls the Casso API v2 (`/transactions`, `/userInfo`) with the key and a date filter. No order or customer data is sent.

## Before you go live

Casso has no sandbox: its *Gọi thử* button and a demo bank account only simulate a transaction. Test the webhook there, then the full flow with a small real transfer. Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Refunds are manual (transfer back, then register it in Odoo).

## Known issues

- Tested on a real Casso account (2026-11-10, VietinBank, 2.000 VND, Webhook V2): a sales order paid through its portal link and an order paid through the `website_sale` checkout were both confirmed by the webhook. Not yet tested: the API key fallback, cancel, expiry after 24 hours, wrong amount.
- A customer who edits the amount or the memo in the banking app causes an error or a missed match; the QR page tells them not to.
- A second transfer with the same code (the customer pays twice) is not flagged in Odoo.
- Casso syncs the bank on its own schedule (it may lag the real transfer by up to a few minutes, depending on the bank). The *check now* button does not force Casso's sync (limited to one call per bank account per minute): press it again.
- The request timestamp `t` is part of the signature but is not checked for age: replays are harmless because a confirmed transaction does not change.

## Disclaimer

This product is developed by a third party and is not an official product of Casso.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của Casso.

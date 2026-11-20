# Payment Provider: SePay (`payment_vn_sepay`)

SePay as a standard Odoo payment provider: website checkout (`website_sale`), customer portal and invoice / sales order payment links. The customer sees a VietQR page, pays by bank transfer from any Vietnamese banking app, and SePay tells Odoo when the money is in.

- Version: 19.0.1.1.10 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `payment` and the free `l10n_vn_bank_list` (Vietnam Bank List: the bank is picked from its `res.bank` records, BIC = NAPAS BIN). Independent from the POS apps (`pos_payment_vn_*`), which are separate products.
- Currency: VND only. Support: minhhong.erp@gmail.com
- User guide (setup, test, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it differs from PayOS

SePay does not create payments. It watches your bank account and reports every incoming transfer, so:

- The QR is a **static VietQR built by this module** (bank BIN, account number, amount, memo). Nothing is sent to SePay or to a QR service to create it.
- Each payment gets a random **payment code** (prefix + 8 characters, kept in `provider_reference`). The QR pre-fills it as the transfer memo, preceded by `SEVQR` (required by SePay on personal VietinBank accounts, switchable). The webhook is matched on that code.
- The customer lands on a page of this module (`/payment/sepay/pay/...`) with the QR, the bank details and the memo. It polls every 3 s and hands over to the standard payment status page once the transaction is confirmed. A button *I have paid, check now* asks SePay immediately (needs the optional API token).

## Configure

1. In SePay, link your bank account. The module works with the account itself or with an official virtual account (VA): enter in Odoo the number you want in the QR.
2. In Odoo: *Accounting > Configuration > Payment Providers > SePay*: bank, account number, payment code prefix (default `WEB`; use another prefix than the POS app if you run both), state **Enabled** (or **Test**) and **Published**. Enable the currency VND and pick the bank journal in the *Configuration* tab.
3. Copy the **SePay Webhook URL** and **Webhook API Key** shown on the provider (the key is generated at install; **Generate Webhook Key** replaces it).
4. In SePay > *WebHooks > Add webhook*: URL = the Webhook URL (`/payment/sepay/webhook/<provider id>`, public HTTPS), event *money in*, authentication **API Key** with the key from Odoo, content type JSON. SePay may send several webhooks to different URLs: keep the POS app and the website on their own webhooks. *Send test* is answered with `{"success": true}` and ignored.
5. Optional: paste a SePay **API token** (*Company > API Access*; in Test Mode for a sandbox token) and set **API Environment** to match. Press **Check API Token**. Without it a lost webhook is never recovered; with it a cron (every 5 min) and the *check now* button ask SePay for the transactions.

SePay's *Payment code structure* setting only recognises one prefix per company. The module does not depend on it: when SePay's `code` is empty it reads the transfer content.

## Matching and safety rules

- The webhook is authenticated by `Authorization: Apikey <key>` (compared in constant time), checked against the provider named in the URL. SePay does not sign the body: keep the URL on HTTPS and rotate the key if it leaks.
- Only `transferType = in` on the configured account number (or its VA, `subAccount`) is considered; everything else is acknowledged and ignored. The code is read from `code`, then from `content` (upper-cased, spaces and punctuation removed, because banks alter the memo).
- A transfer whose amount differs from the transaction puts it in **error** instead of confirming the order; the money stays on your bank account, handle it by hand.
- Money that arrives after the transaction was cancelled still confirms it. Replays change nothing; a second transfer with the same code is ignored (check your SePay transaction list).
- A pending payment nobody paid is cancelled after 24 hours by the cron.
- The access token of the QR page (HMAC of the transaction id, reference and amount) is required to open the page and its state route.

## Data sent to SePay

Only with an API token: your Odoo server calls the SePay API v2 (`/transactions`, `/bank-accounts`) with the token and a date filter. No order or customer data is sent.

## Before you go live

SePay has a **Test Mode** (toggle in the SePay sidebar; separate bank accounts, webhooks and API tokens) with *Simulate transaction*. Test the webhook flow there first, then the full flow with a small real transfer. Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Refunds are manual (transfer back, then register it in Odoo).

## Known issues

- Tested in SePay Test Mode (2026-11-09, simulated 2.000 VND transfer): the webhook confirmed the transaction, and the API token fallback confirmed another one with the webhook off. Not yet tested: the website checkout (`website_sale`), a real transfer (personal VietinBank with `SEVQR`), cancel, expiry, wrong amount.
- A customer who edits the amount or the memo in the banking app causes an error or a missed match; the QR page tells them not to.
- A second transfer with the same code (the customer pays twice) is not flagged in Odoo.

## Disclaimer

This product is developed by a third party and is not an official product of SePay.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của SePay.

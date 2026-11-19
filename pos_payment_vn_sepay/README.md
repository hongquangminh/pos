# POS VN QR Pay: SePay (`pos_payment_vn_sepay`)

SePay adapter for POS Vietnam QR Pay: the customer scans a VietQR in the POS, SePay reports the incoming transfer by webhook and the payment is matched by the transfer memo.

- Version: 20.0.1.3.0 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`) and the free `l10n_vn_bank_list` (Vietnam Bank List: the bank is picked from its `res.bank` records, BIC = NAPAS BIN)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it differs from PayOS

SePay does not create payments. It watches your bank account and tells Odoo about every incoming transfer, so:

- The QR is a **static VietQR built by this module** (bank BIN, account number, amount, memo). Nothing is sent to SePay or any QR service to create it.
- Each payment gets a random **payment code** (`POS` + 8 characters, kept in `provider_ref`). The customer's bank app pre-fills it as the memo, prefixed with `SEVQR` (required by SePay on personal VietinBank accounts, switchable per account); the webhook is matched by that code.
- A QR cannot be cancelled or expire at the bank. Cancelling in the POS only closes the intent. If the transfer arrives afterwards, the intent becomes `mismatch` and the cashier is alerted.

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. In SePay, link your bank account (*Bank accounts*). The module works with the account itself or with an official virtual account (VA): enter in Odoo the number you want in the QR, VA or main account.
2. In SePay > *Company > General settings > Payment code structure*, turn on payment code recognition with prefix `POS` (2 to 5 letters; the same prefix goes on the Odoo account). Recognition is optional: the module also searches the transfer content when SePay's `code` field is empty.
3. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **SePay**: bank, account number, code prefix. Copy the generated **Webhook API Key** and the **Webhook URL**.
4. In SePay > *WebHooks > Add webhook*: URL = the Webhook URL (`/vn_pay/sepay/<account_id>/webhook`, public HTTPS), event *money in*, authentication **API Key** with the key from Odoo, content type JSON. Use the **Send test** button in SePay: an unknown test transfer is ignored and answered with `{"success": true}`.
5. Optional: paste a SePay **API token** (*Company > API Access*; in Test Mode for a sandbox token) and set **API Environment** to match: *Live* (`userapi.sepay.vn/v2`) or *Test Mode (sandbox)* (`userapi-sandbox.sepay.vn/v2`). Tokens do not work across environments (HTTP 401). Press **Check Connection**. Without a token a lost webhook is never recovered automatically; with it the cron (every 2 min) and the *Check payment status* button ask SePay for the transactions. The webhook itself does not depend on this setting.
6. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

## Matching and safety rules

- The webhook is authenticated by `Authorization: Apikey <key>` (compared in constant time). SePay does not sign the body, so keep the URL on HTTPS and rotate the key with **Generate Webhook Key** if it leaks.
- Only `transferType = in` on the configured account number (or its VA, `subAccount`) is considered. Other accounts and outgoing transfers sent to the same webhook are ignored.
- The code is read from SePay's `code`, then from `content` (upper-cased, spaces and punctuation removed, because banks alter the memo).
- SePay's transaction `id` is the idempotency key: retries and manual resends change nothing. A second transfer with the same code becomes a separate `mismatch` record.
- Wrong amount (short, over), late money after cancel/expiry and a transfer without a known code are never auto-accepted. The first three are visible as `mismatch` in *VN QR Payments*; a transfer whose memo has no valid code is not linked to any order, find it in the SePay transaction list.
- SePay retries a failed webhook for about 33 minutes, then stops. The API token fallback covers the rest.

## Data sent to SePay

Only with an API token: your Odoo server calls the SePay API v2 (`/transactions`, `/bank-accounts`) with the token and a date filter. No order or customer data is sent. Webhook payloads from SePay are stored on the payment record for audit.

## Tested

In SePay Test Mode (2026-11-07): the webhook confirmed a payment, and the API token fallback (Check payment status) confirmed another one. Not yet tested: a real transfer through a bank (personal VietinBank needs `SEVQR`, see above).

## Before you go live

SePay has a **Test Mode** (toggle in the SePay sidebar; separate bank accounts, webhooks and API tokens) with *Simulate transaction*. Test the webhook flow there first, then the full flow with a small real transfer. For the API-token fallback in Test Mode create the token in Test Mode and set API Environment to *Test Mode (sandbox)*; switch the account to a Live token and *Live* for production. Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Refunds are manual.

## Disclaimer

This product is developed by a third party and is not an official product of SePay.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của SePay.

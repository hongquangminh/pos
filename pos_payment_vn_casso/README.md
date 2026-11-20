# POS VN QR Pay: Casso (`pos_payment_vn_casso`)

Casso adapter for POS Vietnam QR Pay: the customer scans a VietQR in the POS, Casso reports the incoming transfer by webhook and the payment is matched by the transfer memo.

- Version: 20.0.1.3.2 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`) and the free `l10n_vn_bank_list` (Vietnam Bank List: the bank is picked from its `res.bank` records, BIC = NAPAS BIN)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it differs from PayOS

Casso does not create payments. It watches your bank account and tells Odoo about every transfer, so:

- The QR is a **static VietQR built by this module** (bank BIN, account number, amount, memo). Nothing is sent to Casso or any QR service to create it.
- Each payment gets a random **payment code** (`POS` + 8 characters, kept in `provider_ref`). The customer's bank app pre-fills it as the memo; the webhook is matched by that code, searched in Casso's `description`.
- A QR cannot be cancelled or expire at the bank. Cancelling in the POS only closes the intent. If the transfer arrives afterwards, the intent becomes `mismatch` and the cashier is alerted.

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. In Casso (my.casso.vn), link your bank account. The module works with the account itself or with a virtual account: enter in Odoo the number you want in the QR.
2. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **Casso**: bank, account number, code prefix. Save it and copy the **Webhook URL** (`/vn_pay/casso/<account_id>/webhook`, public HTTPS).
3. In Casso > *Kết nối > Tích hợp > Thêm tích hợp*, choose **Webhook V2** (not the old "Webhook": it uses another authentication and is not supported). URL = the Webhook URL, pick the bank account. Casso generates the **Key bảo mật**: paste it into the **Webhook Secret Key** of the Odoo account. Turn on *Strict mode*: the module answers `{"success": true}`. Press **Gọi thử** in Casso: the sample transaction is ignored and answered `200`.
4. Optional: create an API key in Casso > *Thiết lập > Api Keys*, paste it in **API Key** and press **Check Connection**. Without it a lost webhook is never recovered automatically; with it the cron (every 2 min) and the *Check payment status* button ask Casso for the transactions.
5. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

## Matching and safety rules

- The webhook is authenticated by the `X-Casso-Signature: t=<ms>,v1=<hex>` header: HMAC-SHA512 of `<t>.<JSON with sorted keys>` with the Key bảo mật, compared in constant time. With no key set, every webhook is rejected (HTTP 401).
- Only incoming transfers (`amount > 0`) on the configured account number (or its virtual account) are considered. Other accounts and outgoing transfers sent to the same webhook are ignored.
- The code is read from `description` (upper-cased, spaces and punctuation removed, because banks alter the memo).
- Casso's transaction `id` is the idempotency key: retries and Casso's *Replay* change nothing. A second transfer with the same code becomes a separate `mismatch` record.
- Wrong amount (short, over), late money after cancel/expiry and a transfer without a known code are never auto-accepted. The first three are visible as `mismatch` in *VN QR Payments*; a transfer whose memo has no valid code is not linked to any order, find it in the Casso transaction list.
- Casso retries a failed webhook for 24 hours (up to 17 times), then pauses the integration (status *Tạm dừng*): replay the held events from the Casso screen after fixing the cause. The API key fallback covers the rest.

## Data sent to Casso

Only with an API key: your Odoo server calls the Casso API v2 (`/transactions`, `/userInfo`) with the key and a date filter. No order or customer data is sent. Webhook payloads from Casso are stored on the payment record for audit.

## Known issues

- Tested once on staging against a real Casso account (2026-11-09): Webhook V2, personal VietinBank account, 2.000 VND, the payment was confirmed 28 s after the QR was shown. The real payload matched the documented one (it also carries `booking_date` and `currency`, which are covered by the signature). VietinBank put its own code in front of the memo (`ZP7DF8MK3I4I POS33QFNKF2`); the code is still found. Not yet tested: the API key polling fallback, short/late/replayed payments, other banks, and Casso's free-plan limits. Whether the `id` returned by the transactions API equals the webhook `id` is not documented, so the polling fallback does not record it; the webhook names the payment later.
- Casso syncs the bank on its own schedule (it may lag the real transfer by up to a few minutes, depending on the bank). The module does not call Casso's force-sync endpoint (limited to one call per bank account per minute); the cashier can press *Check payment status* again.
- The request timestamp `t` is part of the signature but is not checked for age: replays are stopped by the transaction `id`.

## Before you go live

Casso has no sandbox: its *Gọi thử* button and a demo bank account only simulate a transaction. Test the webhook there, then the full flow with a small real transfer. Refund requests are declined when the module was deployed to production without testing, or tested with a large amount.

Refunds are manual.

## Disclaimer

This product is developed by a third party and is not an official product of Casso.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của Casso.

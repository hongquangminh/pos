# POS VN QR Pay: MoMo (Beta) (`pos_payment_vn_momo`)

MoMo adapter for POS Vietnam QR Pay: the customer scans the QR shown by the POS (and by the customer display) with the **MoMo app** and pays from the MoMo wallet. MoMo confirms by IPN.

- Version: 19.0.1.4.4 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it differs from the transfer-QR adapters (PayOS, SePay, Casso)

MoMo is a wallet gateway, not a bank transfer. The QR is the MoMo payment QR returned by the `create` API (`qrCodeUrl`, a `momo://` link), meant for the **scanner inside the MoMo app**. A phone camera does not open it: the MoMo app is required. (If MoMo sends no `qrCodeUrl`, the QR holds the web payment page instead.)

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. Get a merchant account from MoMo: **Partner Code**, **Access Key**, **Secret Key** (MoMo for Business). For tests the MoMo sandbox needs no account: MoMo publishes shared test credentials in its sample code (https://github.com/momo-wallet/payment), and the QR is scanned with the **MoMo test app** (not the production app).
2. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **MoMo**, fill in the three values and keep **MoMo Sandbox** ticked until MoMo gives you the production account.
3. Nothing to register at MoMo: the account's **Webhook URL** (`<web.base.url>/vn_pay/momo/<account id>/ipn`, public HTTPS) is sent to MoMo with every payment request, so each store has its own and no terminal is shared with the website provider `payment_vn_momo`.
3b. Press **Check Connection**: it queries an order that does not exist, so a wrong Partner Code, Access Key, Secret Key or Sandbox switch is refused before the first customer.
4. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

If the IPN is lost, the customer's return from MoMo (signed) or a cron (query API, every 2 minutes) records the payment, and the cashier can press **Check payment status** at once.

## Cancel

MoMo has no call to revoke a payment. When the cashier cancels, the POS forgets the QR but MoMo keeps it valid until it expires; a customer who still pays is recorded as a `mismatch` and the cashier is alerted, as for any late payment.

## Data sent to MoMo

From your Odoo server: the amount in dong, a generated order id, an order text without accents (`Thanh toan POS <order>`), the IPN and return URLs of your Odoo. No customer personal data. IPN payloads are stored on the payment record for audit.

## Before you go live

- Refunds: a POS refund line on a MoMo method sends `/v2/gateway/api/refund` (full or partial, minimum 1,000 VND, from the paid QR of the original order). `resultCode` 0 confirms it; 7000 / 7002 keep it pending (the refund query API is not polled: check the MoMo portal); a refusal lets the cashier transfer by hand.

## Known issues (unconfirmed MoMo behaviour)

- Not yet tested against the MoMo sandbox or a production account: the signatures and fields follow MoMo's official sample code, the HTTP 204 acknowledgement and the `resultCode` meanings follow the MoMo documentation as far as it could be read (the documentation site could not be fetched when this module was written). Test one payment in the sandbox before production.
- **Payment Type** of the account: `captureWallet` (default) shows the QR of the MoMo app; `payWithATM` and `payWithCC` show the QR of MoMo's web payment page, so a phone camera opens it and a test card can be used without the MoMo test app. Card types are untested here and must be enabled by MoMo for the partner code.
- Whether the `momo://` QR of `captureWallet` is accepted by every version of the MoMo app, and by the camera of a phone without the app, is unconfirmed.
- The answer of the query API carries no signature that MoMo documents: a paid answer is believed only when it names this payment (`orderId`) and your partner code, over HTTPS (a custom **MoMo API URL** must be `https://`).
- A refund that MoMo answers with `resultCode` 7000 / 7002 (in progress) stays **pending** for good: the refund query API is not polled, so someone has to check the MoMo portal and close it by hand. It waits for a real MoMo account to confirm the query API (issue #131).

## Disclaimer

This product is developed by a third party and is not an official product of MoMo.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của MoMo.

# POS VN QR Pay: VNPay (`pos_payment_vn_vnpay`)

VNPay adapter for POS Vietnam QR Pay: the customer scans the QR shown by the POS (and by the customer display), lands on the VNPay payment page and pays there with VNPAY-QR in a banking app, a domestic or international card, or the VNPay app. VNPay confirms by IPN.

- Version: 20.0.1.3.3 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- Depends on `pos_payment_vn_base` (a separate app, also required: `pip install qrcode`)
- Support: minhhong.erp@gmail.com
- User guide (setup, several stores, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

**Test status:** a real 2,000 VND payment went through this app on a production VNPay terminal (2026-11-13). The IPN call from VNPay's servers has not been confirmed yet: until it is, the payment is recorded by the customer's signed return or by the `querydr` poll, so check the first live payments on your terminal.

## How it differs from the transfer-QR adapters (PayOS, SePay, Casso)

VNPay is a payment gateway, not a bank transfer. The QR does not hold a bank account: it holds a short link of your Odoo (`/vn_pay/vnpay/pay/<id>/<token>`) that forwards the customer's phone to the signed VNPay payment page. So the customer scans it with the **phone camera** (or a QR reader), not from inside a banking app's "scan QR" screen, then picks how to pay on the VNPay page.

## Install

Install `pos_payment_vn_base` requirements first (see its README), then install this module.

## Configure

1. Get a terminal from VNPay: **TmnCode** and **HashSecret**. For tests, register on the sandbox (https://sandbox.vnpayment.vn/devreg): the activation email carries both and a test card (bank NCB, card 9704198526191432198, name NGUYEN VAN A, issued 07/15, OTP 123456).
2. In Odoo: *Point of Sale > Configuration > VN QR Receiving Accounts*, create an account with provider **VNPay**, fill in the two values and keep **VNPay Sandbox** ticked until VNPay gives you the production terminal.
3. Give VNPay the **Webhook URL** shown on the account: it is the IPN URL (`<web.base.url>/vn_pay/vnpay/ipn`, public HTTPS; sandbox: merchant portal > Account information > edit the terminal; production: ask VNPay). One IPN URL serves every store that uses this terminal; a store with its own terminal has its own account.
3b. Press **Check Connection**: it asks VNPay about a payment that does not exist, so a wrong TmnCode, HashSecret or Sandbox switch is refused before the first customer. The IPN URL registered at VNPay cannot be checked from Odoo.
4. On the POS payment method set *Integrate with* = **Vietnam QR (webhook)**, pick the receiving account. Journal: bank; POS currency: VND.

Use a terminal of its own for the POS: VNPay keeps one IPN URL per terminal, and the website provider `payment_vn_vnpay` has another.

Payment links last 15 minutes. If the IPN is lost, the customer's return from VNPay (signed) or a cron (`querydr`, every 2 minutes) records the payment, and the cashier can press **Check payment status** at once.

## Cancel

VNPay cannot revoke a payment link. When the cashier cancels, the QR link stops forwarding to VNPay (the customer sees "this QR is no longer valid") and the VNPay link expires by itself. A customer who was already on the VNPay page and pays anyway is recorded as a `mismatch` and the cashier is alerted, as for any late payment.

## Data sent to VNPay

From your Odoo server and the customer's phone: the amount in dong, a generated reference, an order text without accents (`Thanh toan POS <order>`), the return URL of your Odoo and the cashier's IP address (required by VNPay). No customer personal data. IPN payloads are stored on the payment record for audit.

## Before you go live

- The production payment and API addresses are the defaults of the module (`pay.vnpay.vn`); VNPay gives yours in the go-live email. Put them in the *Payment URL* / *API URL* fields of the account if they differ.
- Refunds: a POS refund line on a VNPay method sends the `refund` command (full `02` or partial `03`, from the paid QR of the original order). Code `00` confirms it; the money reaches the customer when VNPay and the bank process it. It needs the refund service enabled on your terminal: if VNPay refuses, the cashier can transfer by hand.

## Known issues (unconfirmed VNPay behaviour)

- The IPN call from the VNPay servers has not been observed on a real payment yet (the real test was closed by the signed return / `querydr`). Make sure VNPay has your IPN URL, and watch the first payments.
- A payment VNPay flags as suspicious (response code `07`) stays pending until you accept it in the merchant portal; the cashier can press **Check payment status** afterwards.
- A customer who scans the QR from inside a banking app's own scanner may see a link instead of a payment: use the phone camera.

## Disclaimer

This product is developed by a third party and is not an official product of VNPAY.

Sản phẩm này được phát triển bởi bên thứ ba, không phải là sản phẩm chính thức của VNPAY.

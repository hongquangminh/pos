POS VN QR Pay: ZaloPay user guide
=================================

ZaloPay is a payment gateway. For each sale Odoo creates an order through the ZaloPay API and ZaloPay returns a NAPAS
VietQR that the customer pays in the ZaloPay app or any banking app; ZaloPay confirms by callback. The money goes to
your ZaloPay merchant account, not straight to your bank. Install and store setup common to every adapter are in the
guide of *POS Vietnam QR Pay*; this page is what is specific to ZaloPay.

.. contents::
   :local:
   :depth: 1

What you need from ZaloPay
--------------------------

A merchant account with an **App ID**, **Key 1** and **Key 2**. Sandbox: ask ZaloPay (your business contact or the
integration chat group). Production: register at https://mc.zalopay.vn/user-register; ZaloPay gives the production
values after its checks.

Set up
------

1. In Odoo, run *VN QR Quick Setup* with provider **ZaloPay**. On the receiving account fill in **App ID**, **Key 1**
   (signs the orders Odoo sends) and **Key 2** (checks the callbacks ZaloPay sends). Keep **ZaloPay Sandbox** ticked
   until ZaloPay gives you the production account.
2. Nothing to register: the account's **Webhook URL** (``<web.base.url>/vn_pay/zalopay/<account id>/callback``) is sent
   with every order as its callback URL. In production it must be public HTTPS. You may also set it as the app's
   callback URL in the ZaloPay Merchant Portal.
3. For production, untick **ZaloPay Sandbox**. If ZaloPay gives another address, put it in **ZaloPay API URL**.

One account per store or per ZaloPay app: the callback URL carries the account id, so several stores can share one Odoo.

Test before production
----------------------

Pay once on the sandbox (the ZaloPay sandbox app scans the QR), then once with a **small real amount** on production.
ZaloPay's own integration process ends with a check by its QC team in the sandbox and a few real transactions in
production.

How it behaves
--------------

* Orders last 15 minutes. If the callback is lost, the query API (every 2 minutes) records the payment; **Check payment
  status** asks at once.
* ZaloPay has no cancel call. After the cashier cancels, the order expires by itself; a customer who still pays is
  recorded as **Mismatch** and the cashier is alerted.
* A failed card payment can be retried on the same order, so Odoo never closes a payment as cancelled on ZaloPay's word:
  it expires after 30 minutes.
* **Refunds** are sent through ZaloPay (full or partial, from the paid QR of the original order). ZaloPay only confirms
  that it received the request: the refund stays **pending** in *VN QR Refunds* until ZaloPay's refund query (checked every 10
  minutes) says success. A refusal lets the cashier transfer by hand. ZaloPay can refuse a partial refund on some
  payment sources.

Troubleshooting
---------------

Common problems are in the base guide. ZaloPay specifics:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - *ZaloPay refused the payment: ...*
     - ZaloPay rejected the order (App ID, key 1, amount, or the app's permissions).
     - Read the text after the colon, then check the three values and the sandbox switch.
   * - *ZaloPay is not reachable: ...*
     - The server cannot call ZaloPay's API.
     - Check outbound HTTPS and the API URL.
   * - The QR opens only in the ZaloPay app
     - Your account has no NAPAS VietQR product, so ZaloPay returned no ``qr_code`` and the QR holds the order link.
     - Ask ZaloPay to enable it if you need banking apps to scan it.
   * - Log: *ZaloPay callback with a bad signature for account N*
     - **Key 2** on the account is not the app's, or the callback is for another app.
     - Copy Key 2 again.
   * - Customer paid, POS still waits
     - The callback did not reach Odoo.
     - Check ``web.base.url`` (public HTTPS); press **Check payment status**.
   * - Refund stays pending, or HTTP 403 on refund
     - ZaloPay has not enabled refunds for your app (the sandbox app answered 403).
     - Ask ZaloPay to enable refunds (and register the server IP if required) before relying on automatic refunds.
   * - Payment with a ZaloPay promotion shows Mismatch
     - The callback amount may be the net amount (not confirmed).
     - Check the amounts in the ZaloPay portal.

Support: minhhong.erp@gmail.com. Not an official product of Zalopay.

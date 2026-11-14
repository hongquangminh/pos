POS VN QR Pay: VNPay user guide
===============================

VNPay is a payment gateway. The QR in the POS holds a short link of your Odoo that forwards the customer's phone to the
signed VNPay payment page, where the customer pays with VNPAY-QR in a banking app, a card, or the VNPay app; VNPay
confirms by IPN. Install and store setup common to every adapter are in the guide of *POS Vietnam QR Pay*; this page is
what is specific to VNPay.

.. contents::
   :local:
   :depth: 1

What you need from VNPay
------------------------

A **terminal** with its **TmnCode** and **HashSecret**. For tests register on the VNPay sandbox
(https://sandbox.vnpayment.vn/devreg): the activation email carries both, and VNPay publishes a test card there.
Use a terminal **of its own** for the POS: VNPay keeps one IPN URL per terminal, and a website payment provider needs
another one.

Set up
------

1. In Odoo, run *VN QR Quick Setup* with provider **VNPay**. On the receiving account fill in **Terminal Code
   (TmnCode)** and **Hash Secret**. Keep **VNPay Sandbox** ticked until VNPay gives you the production terminal.
2. Give VNPay the account's **Webhook URL**: it is the IPN URL (``<web.base.url>/vn_pay/vnpay/ipn``, public HTTPS).
   Sandbox: merchant portal > Account information > edit the terminal. Production: ask VNPay.
   One IPN URL serves every store that uses this terminal; a store with its own terminal has its own account.
3. For production, untick **VNPay Sandbox**. The module defaults to ``pay.vnpay.vn``; if VNPay's go-live email gives
   other addresses, put them in **Payment URL** and **VNPay API URL**.

Test before production
----------------------

Pay once on the sandbox with VNPay's test card, then once with a **small real amount** on the production terminal.
Check in *VN QR Payments* that the payment is **Paid**. VNPay's IPN call has not been observed on a real payment yet (the
first live test was closed by the customer's signed return and by the ``querydr`` poll): make sure VNPay has your IPN URL and
watch the first live payments.

How it behaves
--------------

* The customer scans the QR with the **phone camera** (or a QR reader), not from inside a banking app's own scanner,
  which may show a link instead of a payment. The VNPay page then offers the payment methods.
* The payment link lasts 15 minutes. If the IPN is lost, the customer's return from VNPay (signed) or the ``querydr``
  poll (every 2 minutes) records the payment, and **Check payment status** asks at once.
* VNPay cannot revoke a link. After the cashier cancels, the QR shows *This QR is no longer valid* and the link expires
  by itself. A customer already on the VNPay page who pays anyway is recorded as **Mismatch**.
* A payment VNPay flags as suspicious (response code 07) stays pending until you accept it in the VNPay merchant
  portal; press **Check payment status** afterwards.
* **Refunds** are sent through VNPay (full, or partial from the paid QR of the original order). Code 00 confirms the
  request; the money reaches the customer when VNPay and the bank process it. It needs the refund service enabled on
  your terminal: if VNPay refuses, the cashier transfers by hand.

Troubleshooting
---------------

Common problems are in the base guide. VNPay specifics:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - Customer scans and sees *This QR is no longer valid*
     - The QR was cancelled, paid or expired (it only forwards while the payment is open).
     - Show a new QR.
   * - Customer scans and sees *Not found*
     - The QR link is damaged or belongs to another database.
     - Show a new QR.
   * - VNPay's page shows an error instead of the payment
     - Most often the TmnCode or HashSecret, or the Check the keys, and that **VNPay Sandbox** environment, does not match the terminal.
     - matches the terminal.
   * - Customer paid, POS still waits
     - VNPay has no IPN URL for the terminal, or it cannot reach Odoo.
     - Give VNPay the IPN URL; meanwhile press **Check payment status**.
   * - Payment stays pending after VNPay says paid
     - Response code 07 (suspicious).
     - Accept the payment in the VNPay portal, then press **Check payment status**.
   * - *VNPay answered with an invalid signature.*
     - The Hash Secret on the account is not the terminal's, or the URL is not VNPay's.
     - Copy the Hash Secret again; check the Payment/API URL fields.
   * - *VNPay is not reachable: ...*
     - The server cannot call VNPay's API.
     - Check outbound HTTPS and the API URL.
   * - Customer cannot open the QR in the bank app
     - The banking app's own scanner does not follow web links.
     - Use the phone camera.

Support: minhhong.erp@gmail.com. Not an official product of VNPAY.

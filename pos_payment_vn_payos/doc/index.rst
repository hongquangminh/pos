POS VN QR Pay: PayOS user guide
===============================

The customer scans a PayOS QR in the POS and pays by bank transfer; PayOS confirms by webhook. Install and store
setup common to every adapter (Quick Setup wizard, several stores, who sees what, reports) are in the guide of
*POS Vietnam QR Pay*; this page is what is specific to PayOS.

.. contents::
   :local:
   :depth: 1

What you need from PayOS
------------------------

A PayOS **payment channel** with its three values: **Client ID**, **API Key** and **Checksum Key** (PayOS dashboard).
PayOS has no sandbox: the channel is the real one. A channel has a **single webhook URL**, so use one channel per store
and keep it apart from the channel used for website payments.

Set up
------

1. *Point of Sale > Configuration > VN QR Quick Setup*: provider **PayOS**, name the store, pick the bank journal.
   (Or create the receiving account and payment method by hand, see the base guide.)
2. On the receiving account fill in **Client ID**, **API Key** and **Checksum Key**, and save.
3. Press **Register Webhook**. Odoo sends the account's *Webhook URL* (``<web.base.url>/vn_pay/payos/<account id>/webhook``)
   to PayOS; success shows *Webhook registered*. Your ``web.base.url`` must be public HTTPS.
4. Check the payment method: *Integrate with* = **Vietnam QR (webhook)**, the account selected, a bank journal, POS currency VND.

For another store, repeat with its own PayOS channel and its own receiving account.

Test before production
----------------------

PayOS has no sandbox, so a test is a real payment: use a **small amount**, on a separate receiving account and Point
of Sale (check the minimum amount of your channel; it was 2.000 VND on the one we tested). Pay once and check that:

* the QR dialog closes by itself and the order is paid,
* *Point of Sale > Reporting > VN QR Payments* shows the payment as **Paid**,
* a cancelled QR shows **Cancelled**.

How it behaves
--------------

* The payment link lasts 15 minutes. After that the QR no longer pays: cancel and show a new one.
* The transfer memo is ``POS`` followed by six digits; it is what the bank statement shows (and what the
  bank reconciliation app matches on).
* Cancelling in the POS cancels the link at PayOS.
* A paid amount different from the QR amount is never accepted: it becomes **Mismatch** and the cashier is alerted.
* Refunds are manual: transfer the money back, then confirm in the POS.

Troubleshooting
---------------

Common problems (QR not closing, mismatch, access errors, webhook 401/404) are in the base guide. PayOS specifics:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - *PayOS refused the request: ...* when the QR is created
     - Wrong client ID, API key or checksum key; amount below the channel minimum; channel not active.
     - Read the text after the colon (it is PayOS's own description), then check the three keys, the amount and the channel in the PayOS dashboard.
   * - *PayOS refused the request: ...* on **Register Webhook**
     - PayOS refused the URL; the text after the colon says why.
     - Check ``web.base.url`` is public HTTPS and reachable from outside, then press it again.
   * - *PayOS is not reachable: ...*
     - The server cannot call ``api-merchant.payos.vn``.
     - Check outbound HTTPS and PayOS's status.
   * - Payments of a second store never arrive
     - Two stores share one channel, and the channel has one webhook URL.
     - Create a channel per store, one receiving account each, and register each webhook.
   * - Log: *VN payment webhook with a bad signature*
     - The checksum key on the account is not the channel's.
     - Copy the checksum key from the channel again.

Known limits (not documented by PayOS)
--------------------------------------

* The module uses the webhook ``reference`` as the idempotency key. If PayOS ever reused one reference for two
  transfers, the second would be ignored instead of flagged. It was unique on every real payment tested; if PayOS
  shows money Odoo did not record, compare the references.
* It is unknown whether PayOS retries a failed webhook. If not, the polling fallback (every 2 minutes) and
  **Check payment status** cover a lost one.
* One link paid in two parts is not confirmed. Bank and wallet apps lock the QR amount, so a customer scanning the QR cannot
  underpay; a manual transfer of another amount was not tested. If it is accepted, each later partial transfer
  is shown as an extra **Mismatch** row although the order is fully paid: check the amounts in the PayOS dashboard.

Support: minhhong.erp@gmail.com. Not an official product of payOS.

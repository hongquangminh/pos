POS VN QR Pay: Casso user guide
===============================

Casso watches your bank account and reports every transfer to Odoo by Webhook V2. Odoo builds a VietQR with a unique
payment code in the memo and matches the transfer to it. Install and store setup common to every adapter are in the
guide of *POS Vietnam QR Pay*; this page is what is specific to Casso.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A Casso account (my.casso.vn) with your bank account linked. You can use the account itself or a virtual account:
  enter in Odoo the number you want in the QR.
* The free **Vietnam Bank List** app (installed with this module): the bank is picked from it, and its BIC (the NAPAS
  BIN) is what the QR carries.

Set up
------

1. In Odoo, run *VN QR Quick Setup* with provider **Casso**. On the receiving account fill in **Casso Bank**,
   **Casso Account Number** (letters and digits only) and **Casso Payment Code Prefix** (2 to 5 capital letters,
   default ``POS``). Save, and copy the **Webhook URL**
   (``<web.base.url>/vn_pay/casso/<account id>/webhook``, public HTTPS).
2. In Casso, *Kết nối > Tích hợp > Thêm tích hợp*: choose **Webhook V2**. Do not choose the old "Webhook": it uses
   another authentication and is not supported. URL = the Webhook URL, pick the bank account.
3. Casso generates the **Key bảo mật**. Paste it into **Webhook Secret Key** on the Odoo account. Without it every
   webhook is refused. Turn on *Strict mode* (Odoo answers ``{"success": true}``).
4. Press **Gọi thử** in Casso: the sample transaction is ignored and answered 200.
5. Optional but recommended: create an API key in Casso (*Thiết lập > Api Keys*), paste it in **API Key** and press
   **Check Connection**. Without it a lost webhook is never recovered by Odoo; with it the cron (every 2 minutes) and
   **Check payment status** ask Casso for the transactions.

Test before production
----------------------

Casso has no sandbox: **Gọi thử** and a demo bank account only simulate a transaction. Test the webhook there, then
the whole flow with a **small real transfer**, on a separate receiving account or Point of Sale.

How it behaves
--------------

* The QR is built by Odoo (bank BIN, account number, amount, a memo holding the payment code: your prefix plus 8
  random characters). Nothing is sent to Casso to create it.
* A QR cannot be cancelled or expire at the bank. Cancelling in the POS only closes the intent; a transfer that
  arrives later becomes **Mismatch** and the cashier is alerted.
* Only incoming transfers (positive amount) on the configured account number or its virtual account count. Outgoing
  transfers and other accounts sent to the same webhook are ignored.
* A wrong amount, a late transfer, a second transfer with the same code, or a transfer without a known code is never
  accepted by itself. A transfer whose memo has no valid code is linked to no order: find it in the Casso transaction
  list.
* Banks may put their own text in front of the memo; the code is still found.
* Casso syncs the bank on its own schedule and can lag a real transfer by a few minutes, depending on the bank: press
  **Check payment status** again.
* Refunds are manual.

Troubleshooting
---------------

Common problems are in the base guide. Casso specifics:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - *The Casso receiving account needs a bank and an account number.*
     - Bank or account number is empty.
     - Fill both on the receiving account.
   * - Cannot save: *The payment code prefix must be 2 to 5 upper-case letters (A-Z).*
     - The prefix is not 2 to 5 capital letters.
     - Use letters A-Z only.
   * - Casso's webhook log shows 401, or the Odoo log says *VN payment webhook with a bad signature*
     - **Webhook Secret Key** is empty or is not the key of this integration, or the integration is the old "Webhook" (other authentication).
     - Paste the *Key bảo mật* of this integration; it must be a **Webhook V2** integration.
   * - Casso answers 200, payment stays pending
     - The account number differs from the one in Casso's transaction, or the prefix differs, or the memo lost the code.
     - Use the number Casso reports (account or virtual account) and the same prefix.
   * - Integration shows *Tạm dừng* (paused)
     - Casso retries a failed webhook for 24 hours (up to 17 times), then pauses it.
     - Fix the cause (URL, HTTPS, key), then replay the held events from the Casso screen.
   * - **Check Connection**: *Casso rejected the API key (HTTP 401).*
     - The key was revoked or mistyped.
     - Create a new key in *Thiết lập > Api Keys*.
   * - **Check Connection** warns the account is not among the linked ones
     - The account number in Odoo is not one linked in Casso.
     - Correct the number on the receiving account.
   * - The transfer is real but Odoo is slow
     - Casso has not synced the bank yet.
     - Wait and press **Check payment status**.

Support: minhhong.erp@gmail.com. Not an official product of Casso.

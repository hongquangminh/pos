POS VN QR Pay: SePay user guide
===============================

SePay watches your bank account and reports every incoming transfer to Odoo by webhook. Odoo builds a VietQR with a
unique payment code in the memo and matches the transfer to it. Install and store setup common to every adapter are in
the guide of *POS Vietnam QR Pay*; this page is what is specific to SePay.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A SePay account with your bank account linked (*Bank accounts*). You can use the account itself or an official
  virtual account (VA): enter in Odoo the number you want in the QR.
* The free **Vietnam Bank List** app (installed with this module): the bank is picked from it, and its NAPAS BIN is what the QR carries.

Set up
------

1. In SePay, *Company > General settings > Payment code structure*: turn on payment code recognition with a prefix, for
   example ``POS`` (2 to 5 letters). It is optional: Odoo also finds the code in the transfer content.
2. In Odoo, run *VN QR Quick Setup* with provider **SePay**, then on the receiving account fill in:

   ================================  =====================================================================
   Field                             Value
   ================================  =====================================================================
   SePay Bank                        The bank of the account.
   SePay Account Number              The number to print in the QR: the account or its VA. Letters and
                                     digits only.
   SePay Payment Code Prefix         The same prefix as in SePay (2 to 5 capital letters).
   Add SEVQR to Memo                 Keep on. SePay requires ``SEVQR`` on personal VietinBank accounts;
                                     harmless on other banks.
   Webhook API Key                   Generated for you: copy it to SePay (next step).
   API Environment / API Token       Optional, see step 4.
   ================================  =====================================================================

3. In SePay, *WebHooks > Add webhook*: URL = the account's **Webhook URL**
   (``<web.base.url>/vn_pay/sepay/<account id>/webhook``), event *money in*, authentication **API Key** with the key from
   Odoo, content type JSON. Use SePay's **Send test**: an unknown test transfer is ignored and answered with
   ``{"success": true}``.
4. Optional but recommended: paste a SePay **API Token** (*Company > API Access*), set **API Environment** to the one the
   token was created in (*Live* or *Test Mode*) and press **Check Connection**. Without a token a lost webhook is never
   recovered by Odoo; with it the cron (every 2 minutes) and **Check payment status** ask SePay for the transactions.

Test before production
----------------------

SePay has a **Test Mode** (toggle in the SePay sidebar) with separate accounts, webhooks and tokens, and
*Simulate transaction*. Test the webhook there, then do the whole flow with a **small real transfer**. For the API
fallback in Test Mode, create the token in Test Mode and set **API Environment** to *Test Mode (sandbox)*; switch both
back for production.

How it behaves
--------------

* The QR is built by Odoo (bank BIN, account number, amount, memo ``SEVQR <payment code>``, the code being your prefix plus 8 random characters). Nothing is sent to SePay to create it.
* A QR cannot be cancelled or expire at the bank. Cancelling in the POS only closes the intent; a transfer that arrives
  later becomes **Mismatch** and the cashier is alerted.
* Only incoming transfers on the configured account number (or its VA) count. Other accounts and outgoing transfers
  sent to the same webhook are ignored.
* A wrong amount, a late transfer, a second transfer with the same code, or a transfer without a known code is never
  accepted by itself. A transfer whose memo has no valid code is linked to no order: find it in the SePay transaction
  list.
* SePay retries a failed webhook for about 33 minutes; the API token covers the rest.
* Refunds are manual.

Troubleshooting
---------------

Common problems are in the base guide. SePay specifics:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - *The SePay receiving account needs a bank and an account number.*
     - Bank or account number is empty.
     - Fill both on the receiving account.
   * - Cannot save: *The payment code prefix must be 2 to 5 upper-case letters (A-Z).*
     - The prefix is not 2 to 5 capital letters.
     - Use letters A-Z only, for example ``POS``.
   * - Cannot save a bank: *The NAPAS BIN of <bank> must be 6 digits.*
     - The NAPAS BIN of the bank record is not 6 digits.
     - Correct it on the bank (Vietnam Bank List), or pick another bank.
   * - SePay shows the webhook as delivered (200), but the payment stays pending
     - The account number differs from the one in SePay's transaction, or the prefix differs, or the memo lost the code.
     - Use the number SePay reports (account or VA) and the same prefix in both places.
   * - SePay shows the webhook failed with 401
     - The key in SePay is not the account's **Webhook API Key** (for instance after **Generate Webhook Key**).
     - Copy **Webhook API Key** again. After **Generate Webhook Key**, update SePay.
   * - Personal VietinBank: SePay never reports the transfer
     - The memo lacks ``SEVQR``.
     - Turn **Add SEVQR to Memo** on.
   * - **Check Connection**: *SePay rejected the API token (HTTP 401).*
     - The token belongs to the other environment.
     - Set **API Environment** to the one the token was created in.
   * - Pending payment never recovered after a lost webhook
     - No API token on the account.
     - Add the token (step 4).

Support: minhhong.erp@gmail.com. Not an official product of SePay.

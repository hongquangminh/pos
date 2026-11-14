Payment Provider: SePay user guide
==================================

SePay as a standard Odoo payment provider: website checkout (``website_sale``), the customer portal and invoice or
sales order payment links. The customer sees a VietQR page, pays by bank transfer from any Vietnamese banking app, and
SePay tells Odoo when the money is in. SePay does not create payments: it watches your bank account, and Odoo matches
the transfer to the order by a payment code in the memo. For shop counters see *POS VN QR Pay: SePay*.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A SePay account with your bank account linked. You can use the account itself or an official virtual account (VA):
  enter in Odoo the number you want in the QR.
* The free **Vietnam Bank List** app (installed with this module): the bank is picked from it, and its BIC (the NAPAS
  BIN) is what the QR carries.
* Odoo 19.0 with the *payment* app (and *Website / eCommerce* for the checkout), self-hosted or Odoo.sh. Odoo Online does
  not allow third-party apps.
* ``web.base.url`` set to your public **HTTPS** address, and the currency **VND** enabled.

Set up
------

1. *Accounting > Configuration > Payment Providers > SePay*: pick the **SePay Bank**, fill in the **SePay Account
   Number** (letters and digits only) and the **SePay Payment Code Prefix** (2 to 5 capital letters, default ``WEB``;
   use another prefix than the POS app if you run both). Keep **Add SEVQR to Memo** on: SePay requires ``SEVQR`` on
   personal VietinBank accounts, and it is harmless on other banks.
2. Set the state to **Enabled** (or **Test**) and **Published**, enable **VND**, and pick the bank journal in the
   *Configuration* tab.
3. Copy the **SePay Webhook URL** and the **Webhook API Key** shown on the provider. (The key is generated at install;
   **Generate Webhook Key** replaces it.)
4. In SePay, *WebHooks > Add webhook*: URL = the Webhook URL (``<web.base.url>/payment/sepay/webhook/<provider id>``),
   event *money in*, authentication **API Key** with the key from Odoo, content type JSON. Keep the POS app and the
   website on their own webhooks. SePay's *Send test* is answered ``{"success": true}`` and ignored.
5. Optional but recommended: paste a SePay **API Token** (*Company > API Access*), set **API Environment** to the one the
   token was created in (*Live* or *Test Mode*) and press **Check API Token**. Without it a lost webhook is never
   recovered and the *I have paid, check now* button has nothing to ask.

Test before production
----------------------

SePay has a **Test Mode** (toggle in the SePay sidebar) with separate accounts, webhooks and tokens, and *Simulate
transaction*. Test the webhook there, then pay a **small real transfer**. For the API fallback in Test Mode create the
token in Test Mode and set **API Environment** to *Test Mode (sandbox)*; switch both back for production.

What happens
------------

1. The customer picks **VietQR (SePay)** at checkout and lands on a page of your shop with the QR, the bank details and
   the memo to keep. The page checks every 3 seconds and moves on to the standard payment status page once the transfer
   is confirmed. **I have paid, check now** asks SePay at once (needs the API token).
2. SePay calls the webhook; Odoo reads the payment code from SePay's ``code`` field, then from the transfer content.
3. A matching transfer of the exact amount confirms the transaction. A different amount puts it in **Error**: the money
   stays on your bank account, handle it by hand.
4. Money that arrives after the transaction was cancelled still confirms it. A pending payment nobody paid is cancelled
   after 24 hours.
5. Refunds are manual: transfer back, then register it in Odoo.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - SePay is not offered at checkout
     - The provider is not **Enabled** and **Published**, VND is not enabled on it, or the order is not in VND.
     - Check the state, *Published*, the currency list and the pricelist currency.
   * - Transaction in **Error**: *The SePay receiving account needs a bank and an account number.*
     - Bank or account number is empty on the provider.
     - Fill both.
   * - Cannot save: *The payment code prefix must be 2 to 5 upper-case letters (A-Z).*
     - The prefix is not 2 to 5 capital letters.
     - Use letters A-Z only.
   * - SePay shows the webhook as delivered (200) but the order stays pending
     - The account number differs from the one in SePay's transaction, the prefix differs, or the customer changed the
       memo or the amount.
     - Use the number SePay reports (account or VA) and the same prefix. The QR page tells the customer not to edit
       the memo or the amount.
   * - SePay's webhook log shows 403
     - The key in SePay is not the provider's **Webhook API Key** (for instance after **Generate Webhook Key**).
     - Copy the key again.
   * - Personal VietinBank: SePay never reports the transfer
     - The memo lacks ``SEVQR``.
     - Turn **Add SEVQR to Memo** on.
   * - **Check API Token**: *SePay rejected the API token*
     - The token belongs to the other environment.
     - Set **API Environment** to the one the token was created in.
   * - The customer paid but nothing moved and the webhook is not set up
     - No webhook and no API token.
     - Add one of them. With the token the scheduled action (every 5 minutes) finds the transfer.

Known limits
------------

* Tested in SePay Test Mode (simulated 2.000 VND): the webhook confirmed the transaction, and the API token confirmed
  another one with the webhook off. Not yet tested: the website checkout itself, a real transfer (personal VietinBank
  with ``SEVQR``), cancel, expiry, wrong amount.
* A second transfer with the same code (the customer pays twice) is ignored: check your SePay transaction list.

Support: minhhong.erp@gmail.com. Not an official product of SePay.

Payment Provider: Casso user guide
==================================

Casso as a standard Odoo payment provider: website checkout (``website_sale``), the customer portal and invoice or
sales order payment links. The customer sees a VietQR page, pays by bank transfer from any Vietnamese banking app, and
Casso tells Odoo when the money is in. Casso does not create payments: it watches your bank account, and Odoo matches
the transfer to the order by a payment code in the memo. For shop counters see *POS VN QR Pay: Casso*.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A Casso account (my.casso.vn) with your bank account linked. You can use the account itself or a virtual account:
  enter in Odoo the number you want in the QR.
* The free **Vietnam Bank List** app (installed with this module): the bank is picked from it, and its BIC (the NAPAS
  BIN) is what the QR carries.
* Odoo 19.0 with the *payment* app (and *Website / eCommerce* for the checkout), self-hosted or Odoo.sh. Odoo Online does
  not allow third-party apps.
* ``web.base.url`` set to your public **HTTPS** address, and the currency **VND** enabled.

Set up
------

1. *Accounting > Configuration > Payment Providers > Casso*: pick the **Casso Bank**, fill in the **Casso Account
   Number** (letters and digits only) and the **Casso Payment Code Prefix** (2 to 5 capital letters, default ``WEB``;
   use another prefix than the POS app if you run both).
2. Set the state to **Enabled** (or **Test**) and **Published**, enable **VND**, and pick the bank journal in the
   *Configuration* tab. Save, then copy the **Casso Webhook URL** (``<web.base.url>/payment/casso/webhook/<provider id>``).
3. In Casso, *Kết nối > Tích hợp > Thêm tích hợp*: choose **Webhook V2**, not the old "Webhook" (another
   authentication, not supported). URL = the Webhook URL, pick the bank account. Casso generates the **Key bảo mật**:
   paste it into **Webhook Secret Key** in Odoo. Turn on *Strict mode*. Casso allows several integrations on one bank
   account, so give the website its own Webhook V2 (own URL, own key) and keep the POS app on its own.
4. Press **Gọi thử** in Casso: the sample transaction is ignored and answered 200.
5. Optional but recommended: create an API key in Casso (*Thiết lập > Api Keys*), paste it in **Casso API Key** and
   press **Check API Key**. Without it a lost webhook is never recovered and the *I have paid, check now* button has
   nothing to ask.

Test before production
----------------------

Casso has no sandbox: **Gọi thử** and a demo bank account only simulate a transaction. Test the webhook there, then pay a
**small real transfer** with a test product.

What happens
------------

1. The customer picks **VietQR (Casso)** at checkout and lands on a page of your shop with the QR, the bank details and
   the memo to keep. The page checks every 3 seconds and moves on to the standard payment status page once the transfer
   is confirmed. **I have paid, check now** asks Casso at once (needs the API key).
2. Casso calls the webhook; Odoo reads the payment code from the transfer description.
3. A matching transfer of the exact amount confirms the transaction. A different amount puts it in **Error**: the money
   stays on your bank account, handle it by hand.
4. Money that arrives after the transaction was cancelled still confirms it. A pending payment nobody paid is cancelled
   after 24 hours.
5. Casso syncs the bank on its own schedule and can lag the real transfer by a few minutes, depending on the bank.
6. Refunds are manual: transfer back, then register it in Odoo.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - Casso is not offered at checkout
     - The provider is not **Enabled** and **Published**, VND is not enabled on it, or the order is not in VND.
     - Check the state, *Published*, the currency list and the pricelist currency.
   * - Transaction in **Error**: *The Casso receiving account needs a bank and an account number.*
     - Bank or account number is empty on the provider.
     - Fill both.
   * - Cannot save: *The payment code prefix must be 2 to 5 upper-case letters (A-Z).*
     - The prefix is not 2 to 5 capital letters.
     - Use letters A-Z only.
   * - Casso's webhook log shows 403
     - **Webhook Secret Key** is empty or is not the key of this integration, or the integration is the old
       "Webhook".
     - Paste the *Key bảo mật* of this integration; it must be a **Webhook V2** integration.
   * - Casso answers 200 but the order stays pending
     - The account number differs from the one in Casso's transaction, the prefix differs, or the customer changed the
       memo or the amount.
     - Use the number Casso reports (account or virtual account) and the same prefix. The QR page tells the customer
       not to edit the memo or the amount.
   * - The integration shows *Tạm dừng* (paused)
     - Casso retries a failed webhook for 24 hours (up to 17 times), then pauses it.
     - Fix the cause (URL, HTTPS, key), then replay the held events from the Casso screen.
   * - **Check API Key**: *Casso rejected the API key (HTTP 401)*
     - The key was revoked or mistyped.
     - Create a new key in *Thiết lập > Api Keys*.
   * - **Check API Key** warns the account is not among the linked ones
     - The account number in Odoo is not linked in Casso.
     - Correct the number on the provider.
   * - The transfer is real but the order is late
     - Casso has not synced the bank yet.
     - Wait, or press *I have paid, check now* again.

Known limits
------------

* Tested on a real Casso account (VietinBank, 2.000 VND, Webhook V2): a sales order paid through its portal link and an
  order paid through the website checkout were both confirmed by the webhook. Not yet tested: the API key fallback,
  cancel, expiry after 24 hours, wrong amount.
* A second transfer with the same code (the customer pays twice) is ignored: check your Casso transaction list.

Support: minhhong.erp@gmail.com. Not an official product of Casso.

Payment Provider: ZaloPay user guide
====================================

ZaloPay as a standard Odoo payment provider: website checkout (``website_sale``), the customer portal and invoice or
sales order payment links. The customer is sent to the ZaloPay gateway and pays there with the ZaloPay app, a NAPAS
VietQR in any banking app, an ATM or bank account, or a card (the methods depend on your ZaloPay contract). The money
goes to your ZaloPay merchant account. For shop counters see *POS VN QR Pay: ZaloPay*.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A ZaloPay merchant account with an **App ID**, **Key 1** and **Key 2**. Sandbox: ask ZaloPay (your business contact or
  the integration chat group); they also give a sandbox ZaloPay app to pay with. Production: register at
  https://mc.zalopay.vn/user-register; ZaloPay gives the production values after its checks. Sandbox and production
  credentials are different.
* Odoo 19.0 with the *payment* app (and *Website / eCommerce* for the checkout), self-hosted or Odoo.sh. Odoo Online does
  not allow third-party apps.
* ``web.base.url`` set to your public **HTTPS** address, and the currency **VND** enabled.

Set up
------

1. *Accounting > Configuration > Payment Providers > ZaloPay*: fill in **App ID**, **Key 1** (signs the orders Odoo
   sends) and **Key 2** (checks the callbacks ZaloPay sends).
2. Set the state to **Test** (sandbox, ``sb-openapi.zalopay.vn``) or **Enabled** (production, ``openapi.zalopay.vn``) and
   **Published**, and enable **VND**.
3. Nothing has to be registered: the **Callback URL** shown on the provider (``<web.base.url>/payment/zalopay/callback``)
   is sent with every order. You may also set it as the app's callback URL in the ZaloPay Merchant Portal. In production it
   must be public HTTPS.
4. In the *Configuration* tab pick the bank journal, as for any provider. If ZaloPay gives another API address, put it in
   **ZaloPay API URL**.

Test before production
----------------------

Pay once on the sandbox (the ZaloPay sandbox app pays the order), then once with a **small real amount** on production.
ZaloPay's own integration process ends with a check by its QC team in the sandbox and a few real transactions in
production before it enables your production account.

What happens
------------

1. At checkout the customer picks **ZaloPay** and is sent to the gateway (the order lives 15 minutes).
2. The customer pays. ZaloPay calls the callback and sends the customer back to your shop. The callback is believed only
   when its ``mac`` (checked with Key 2) is correct and its ``app_id`` is yours; Odoo answers ``return_code`` 1, and a
   bad ``mac`` gets -1 and a retry.
3. A paid order confirms the transaction, and with it the order or the invoice payment. A paid amount different from the
   transaction puts it in **Error**.
4. If the callback never arrives, the return page and a scheduled action (every 5 minutes) ask ZaloPay for the status. A
   "failed" or "processing" answer keeps the transaction pending (the customer may retry a card on the same order); the
   scheduled action cancels what nobody paid after the 15 minutes.
5. **Refunds** go through ZaloPay: use the **Refund** button on the transaction (or the refund wizard of an invoice
   payment). ZaloPay only confirms that it received the request, so the refund stays **pending** until the scheduled action
   (every 5 minutes) sees ZaloPay answer *success*. A refused request is an **Error** with ZaloPay's message. ZaloPay refuses
   a partial refund on some payment sources.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - ZaloPay is not offered at checkout
     - The provider is not **Enabled** or **Test** and **Published**, VND is not enabled on it, or the order is not in VND.
     - Check the state, *Published*, the currency list and the pricelist currency.
   * - Transaction in **Error**: *ZaloPay refused the order: ...*
     - ZaloPay rejected the order: App ID, Key 1, amount, or the app's permissions.
     - Read the text after the colon, then check the three values and the state (Test or Enabled).
   * - Customer paid but the order is not confirmed
     - The callback did not reach Odoo.
     - It resolves when the customer returns to the shop, or within 5 minutes by the scheduled action. Check
       ``web.base.url`` (public HTTPS) and that the scheduled action is active.
   * - ZaloPay's callback is answered ``return_code`` -1 (*mac not equal*)
     - **Key 2** on the provider is not the app's, or the callback is for another app.
     - Copy Key 2 again.
   * - Transaction in **Error** after a ZaloPay promotion
     - The callback amount may be the net amount (not confirmed).
     - Compare the amounts in the ZaloPay portal.
   * - Refund stays pending, or the refund call gets HTTP 403
     - ZaloPay has not enabled refunds for your app (the sandbox app answered 403).
     - Ask ZaloPay to enable refunds (and register the server IP if required) before relying on automatic refunds.
   * - Order left unpaid
     - The order expired after 15 minutes.
     - The scheduled action cancels it; the customer starts a new payment.

Known limits
------------

* Tested on the ZaloPay sandbox: a real 2,000 VND payment of a portal link with the sandbox app, closed by the callback.
  Not tested yet: the website checkout, the signed return page on its own, a payment with a promotion.
* Refunds are not confirmed: the sandbox app got HTTP 403 on ``/v2/refund``.
* Whether the order's ``bank_code`` may be empty on every account, and which methods the gateway then shows, depends on
  the contract.

Support: minhhong.erp@gmail.com. Not an official product of Zalopay.

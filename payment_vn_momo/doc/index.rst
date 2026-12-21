Payment Provider: MoMo (Beta) user guide
========================================

MoMo as a standard Odoo payment provider: website checkout (``website_sale``), the customer portal and invoice or
sales order payment links. The customer is sent to the MoMo payment page and pays from the MoMo e-wallet: the QR is
scanned with the MoMo app on a computer, or the page opens the app on a phone. For shop counters see
*POS VN QR Pay: MoMo*.

This app is **Beta**: no payment has gone end to end through it on a real MoMo account yet. Read *Before production*.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A MoMo for Business merchant account (https://business.momo.vn) with a **Partner Code**, an **Access Key** and a
  **Secret Key**. For tests MoMo publishes shared sandbox credentials in its sample code
  (https://github.com/momo-wallet/payment); payments are then made with the **MoMo test app**, not the production app.
* Odoo 19.0 with the *payment* app (and *Website / eCommerce* for the checkout), self-hosted or Odoo.sh. Odoo Online does
  not allow third-party apps.
* ``web.base.url`` set to your public **HTTPS** address, and the currency **VND** enabled.

Set up
------

1. *Accounting > Configuration > Payment Providers > MoMo*: fill in **Partner Code**, **Access Key** and **Secret Key**.
2. Set the state to **Test** (sandbox, ``test-payment.momo.vn``) or **Enabled** (production, ``payment.momo.vn``) and
   **Published**, and enable **VND**.
3. Nothing to register at MoMo: the **MoMo IPN URL** shown on the provider (``<web.base.url>/payment/momo/ipn``, public
   HTTPS) is sent to MoMo with every payment request. The POS app sends its own IPN URL per request too, so the website and
   the POS can share one partner code.
4. In the *Configuration* tab pick the bank journal, as for any provider.
5. **Payment Type** (default MoMo wallet) can be changed to ``payWithATM`` (domestic ATM card) or ``payWithCC`` (credit
   card): MoMo must enable them for your partner code, and they are not tested yet. If MoMo gives other addresses, put them
   in **MoMo API URL**.

Before production
-----------------

The signatures and fields follow MoMo's official sample code, but the app has not been run against the MoMo sandbox or a
production account end to end. Test one payment on the sandbox, then one with a **small real amount**, with a test
product, and check that the order is confirmed and the payment is posted.

What happens
------------

1. At checkout the customer picks **MoMo** and is sent to the MoMo payment page.
2. The customer pays. MoMo calls the IPN and sends the customer back to your shop. Both carry a signature: only a correct
   one is believed (checked with the keys of the provider that created the payment, and the partner code must match).
3. ``resultCode`` 0 confirms the transaction, and with it the order or the invoice payment. 1003, 1005 and 1006
   (cancelled, expired, refused by the customer) cancel it. 1000, 7000, 7002 and 9000 keep it pending. Any other code puts
   it in **Error**, as does a paid amount different from the transaction.
4. The IPN is acknowledged with HTTP 204; a bad signature gets 400.
5. A scheduled action (every 5 minutes) asks MoMo about pending payments and cancels the ones nobody paid after 60 minutes.
   A payment that arrives after a cancel still counts.
6. **Refunds** go through MoMo: use the **Refund** button on the transaction (or the refund wizard of an invoice payment;
   full or partial, minimum 1,000 VND). ``resultCode`` 0 confirms it. 7000 or 7002 keep it pending: the module does not
   poll the refund query API, so check the MoMo portal and close it by hand. Anything else puts the refund transaction in
   **Error** with MoMo's message, and nothing is refunded.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - MoMo is not offered at checkout
     - The provider is not **Enabled** or **Test** and **Published**, VND is not enabled on it, or the order is not in VND.
     - Check the state, *Published*, the currency list and the pricelist currency.
   * - The payment fails when the customer leaves the shop for MoMo
     - MoMo rejected the request: partner code, keys, amount, or a payment type not enabled for your partner code.
     - Check the keys, the state (Test or Enabled) and **Payment Type**; read the transaction's message.
   * - The sandbox QR does not work in the MoMo app
     - The sandbox needs the MoMo test app.
     - Use the test app.
   * - Customer paid but the order is not confirmed
     - The IPN did not arrive.
     - It resolves when the customer returns to the shop, or within 5 minutes by the scheduled action. Check
       ``web.base.url`` and that the scheduled action is active.
   * - MoMo's IPN gets HTTP 400
     - The signature does not match the keys of the provider.
     - Copy the Access Key and Secret Key again.
   * - Transaction in **Error**
     - A paid amount different from the order, or an unknown result code.
     - Read the message on the transaction and the MoMo portal.
   * - A refund stays pending
     - MoMo answered 7000 / 7002.
     - Check the refund in the MoMo portal.

Known limits
------------

* Not yet tested against the MoMo sandbox or a production account (see *Before production*).
* The answer of the query API carries no signature that MoMo documents: a paid answer is believed only when it names
  this payment and your partner code, over HTTPS (a custom **MoMo API URL** must be ``https://``).
* A refund MoMo answers with 7000 / 7002 stays pending for good until someone closes it by hand.

Support: minhhong.erp@gmail.com. Not an official product of MoMo.

Payment Provider: PayOS user guide
==================================

PayOS as a standard Odoo payment provider: website checkout (``website_sale``), the customer portal and invoice or
sales order payment links. The customer is sent to the PayOS page and pays by VietQR bank transfer. This app is
independent from the POS apps; for shop counters see *POS VN QR Pay: PayOS*.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A PayOS **payment channel** with its **Client ID**, **API Key** and **Checksum Key** (PayOS dashboard). PayOS has
  no sandbox: even the test mode of the provider uses the real PayOS API.
* A channel has **one** webhook URL: use a channel of its own for the website, not the one registered for the POS app.
* Odoo 20.0 with the *payment* app (and *Website / eCommerce* for the checkout), self-hosted or Odoo.sh. Odoo Online does
  not allow third-party apps.
* ``web.base.url`` set to your public **HTTPS** address, and the currency **VND** enabled.

Set up
------

1. *Accounting > Configuration > Payment Providers > PayOS*: fill in **Client ID**, **PayOS API Key** and
   **Checksum Key**.
2. Switch the provider on (live or test mode: test mode still uses the real PayOS) and publish it. Enable the
   currency **VND** on the provider.
3. Press **Register Webhook**. Odoo sends PayOS the webhook URL (``<web.base.url>/payment/payos/webhook``); PayOS tests it
   with a call right away. Success shows *Webhook registered*.
4. In the *Configuration* tab pick the bank journal, as for any provider.

Test before production
----------------------

Because PayOS has no sandbox, a test is a real payment: pay a **small amount** (check your channel's minimum amount; it was
2.000 VND on the channel we tested) with a test product or a payment link of a test sales order. Check that the order is
confirmed and the payment is posted.

What happens
------------

1. The customer picks **VietQR (PayOS)** at checkout (the name tells it from the VietQR buttons of other providers).
   Odoo asks PayOS for a payment link, valid 30 minutes, and sends the customer to it.
2. The customer pays. PayOS calls the webhook and sends the customer back to your shop; the return page asks the PayOS
   API for the real status: the address bar is never trusted.
3. A paid link confirms the transaction, and with it the order or the invoice payment. A cancelled or expired link cancels
   it.
4. If the webhook never arrives, the order is still confirmed when the customer comes back, and a scheduled action (every
   5 minutes) asks PayOS about payments still pending.
5. A paid amount different from the transaction puts it in **Error** instead of confirming the order. The money stays
   on your PayOS channel: handle it by hand.
6. Refunds are manual: transfer the money back, then register it in Odoo.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - PayOS is not offered at checkout
     - The provider is not switched on and published, or VND is not enabled on it, or the order is not in VND
       (this provider supports VND only).
     - Check the provider's mode, *Published*, the currency list on the provider and the pricelist currency.
   * - *PayOS refused the request: ...* at checkout or on **Register Webhook**
     - PayOS's own description follows the colon: wrong keys, amount below the channel minimum, channel not active, or a
       webhook URL PayOS cannot reach.
     - Read the text, check the three keys and the channel in the PayOS dashboard; make sure ``web.base.url`` is public
       HTTPS.
   * - Customer paid but the order is not confirmed
     - The webhook did not arrive.
     - It resolves itself when the customer returns to the shop, or within 5 minutes by the scheduled action. Check the
       scheduled action is active and the webhook is registered.
   * - PayOS shows the webhook failed (HTTP 403)
     - The signature does not match the **Checksum Key** of the provider that created the link.
     - Copy the Checksum Key again from the channel.
   * - Transaction in **Error**
     - A paid amount different from the order, or an unknown payment status.
     - Read the message on the transaction and the PayOS dashboard; refund or collect the difference by hand.
   * - Payments never arrive for a second website
     - Two websites or databases share one channel, and a channel has one webhook URL.
     - One channel per shop.

Known limits
------------

* Tested on a real PayOS channel (2.000 VND) with a sales order paid through its portal link. Not yet tested: the
  website checkout itself, a webhook on a channel of its own, cancel and expiry.
* It is unknown whether PayOS retries a failed webhook; the return page and the 5-minute scheduled action cover it.
* Partial payments and overpayments put the transaction in error; the money stays on the channel until you handle it.

Support: minhhong.erp@gmail.com. Not an official product of payOS.

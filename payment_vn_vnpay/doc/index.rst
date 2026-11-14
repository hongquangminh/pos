Payment Provider: VNPay user guide
==================================

VNPay as a standard Odoo payment provider: website checkout (``website_sale``), the customer portal and invoice or
sales order payment links. The customer is sent to the VNPay payment page and chooses there: VNPAY-QR from a banking
app, a domestic card or bank account, an international card, or the VNPay app. For shop counters see
*POS VN QR Pay: VNPay*.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* A VNPay **terminal** with its **TmnCode** and **HashSecret**. For tests register on the VNPay sandbox
  (https://sandbox.vnpayment.vn/devreg): the activation email carries both, the merchant portal address and a test card.
* VNPay keeps **one** IPN URL per terminal: use a terminal of its own for the website, not the one registered for the POS
  app.
* Odoo 19.0 with the *payment* app (and *Website / eCommerce* for the checkout), self-hosted or Odoo.sh. Odoo Online does
  not allow third-party apps.
* ``web.base.url`` set to your public **HTTPS** address, and the currency **VND** enabled.

Set up
------

1. *Accounting > Configuration > Payment Providers > VNPay*: fill in **Terminal Code** and **Hash Secret**.
2. Set the state to **Test** (VNPay sandbox) or **Enabled** (production) and **Published**, and enable **VND**.
3. Give VNPay the **VNPay IPN URL** shown on the provider (``<web.base.url>/payment/vnpay/ipn``, public HTTPS).
   Sandbox: merchant portal > Account information > edit the terminal. Production: ask VNPay.
4. In the *Configuration* tab pick the bank journal, as for any provider.
5. For production, the module defaults to VNPay's ``pay.vnpay.vn`` addresses. If VNPay's go-live email gives others, put
   them in **Payment URL** and **VNPay API URL**.

Test before production
----------------------

On the sandbox pay with VNPay's test card (bank NCB, card 9704198526191432198, name NGUYEN VAN A, issued 07/15, OTP
123456). Then do one payment with a **small real amount** on the production terminal. Check that the order is confirmed
and the payment is posted.

What happens
------------

1. At checkout the customer picks **VNPay** and is sent to the VNPay page (payment window 30 minutes).
2. The customer pays. VNPay calls the IPN and sends the customer back to your shop. Both carry a signed query string:
   only a correct signature is believed.
3. Response code ``00`` confirms the transaction, and with it the order or the invoice payment. ``24`` (customer
   cancelled) and ``11`` (window elapsed) cancel it. Any other code puts it in **Error**. A paid amount different from the
   transaction also puts it in **Error**.
4. If the IPN never arrives, the order is still confirmed when the customer comes back (the return URL is signed), and a
   scheduled action (every 5 minutes) asks VNPay (``querydr``) about pending payments and cancels the ones nobody paid.
5. **Refunds** go through VNPay: use the **Refund** button on the transaction (or the refund wizard of an invoice payment).
   Code ``00`` confirms the request; the money reaches the customer when VNPay and the bank process it. The VNPay refund
   service must be enabled on your terminal. If VNPay refuses, the refund transaction shows its message and nothing is
   refunded.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - VNPay is not offered at checkout
     - The provider is not **Enabled** or **Test** and **Published**, VND is not enabled on it, or the order is not in VND.
     - Check the state, *Published*, the currency list and the pricelist currency.
   * - VNPay's page shows an error instead of the payment
     - Most often the TmnCode or HashSecret, or the state (Test or Enabled), does not match the terminal.
     - Check the keys, and that the state matches the terminal (sandbox or production).
   * - Customer paid but the order is not confirmed
     - VNPay has no IPN URL for the terminal, or it cannot reach Odoo.
     - Give VNPay the IPN URL. Meanwhile the order is confirmed when the customer comes back, or within 5 minutes by the
       scheduled action.
   * - The IPN is answered with an error code in VNPay's portal
     - ``01`` unknown order, ``02`` already confirmed, ``04`` wrong amount, ``97`` bad signature.
     - ``97``: check the Hash Secret. ``04``: compare amounts. ``01``: the order is unknown to this Odoo (a terminal shared with another shop or database).
   * - Payment stays pending after VNPay says paid
     - Response code ``07``: VNPay flags the payment as suspicious.
     - Accept it in the VNPay merchant portal. Whether VNPay then sends a new IPN is not documented; the scheduled action
       asks again.
   * - Transaction in **Error**
     - A paid amount different from the order, or an unknown response code.
     - Read the message on the transaction and the VNPay portal.
   * - *VNPay answered with an invalid signature.*
     - The Hash Secret is not the terminal's, or the API URL is not VNPay's.
     - Copy the Hash Secret again; check the Payment URL and API URL fields.
   * - Refund refused
     - The refund service is not enabled on the terminal.
     - Ask VNPay to enable it; transfer by hand meanwhile.

Known limits
------------

* Tested on a real VNPay terminal (2.000 VND): a sales order paid through its portal link ended as *Done* with its payment
  posted, and a payment cancelled on the VNPay page ended as *Cancelled*. Not yet tested: IPN delivery, the ``querydr``
  fallback, expiry, wrong amount, the website checkout.
* Only the customer-side flow is covered; the sandbox cannot confirm how the production hosts answer ``querydr``.

Support: minhhong.erp@gmail.com. Not an official product of VNPAY.

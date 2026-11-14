POS VN QR Pay: MoMo (Beta) user guide
=====================================

MoMo is a wallet gateway. The POS shows the MoMo payment QR, the customer scans it with the **MoMo app** and pays from
the wallet; MoMo confirms by IPN. Install and store setup common to every adapter are in the guide of
*POS Vietnam QR Pay*; this page is what is specific to MoMo.

This app is **Beta**: no payment has gone end to end through it on a real MoMo account yet. Read *Before production*.

.. contents::
   :local:
   :depth: 1

What you need from MoMo
-----------------------

A MoMo for Business merchant account with a **Partner Code**, an **Access Key** and a **Secret Key**. For tests MoMo
publishes shared sandbox credentials in its sample code (https://github.com/momo-wallet/payment); the sandbox QR is
scanned with the **MoMo test app**, not the production app.

Set up
------

1. In Odoo, run *VN QR Quick Setup* with provider **MoMo**. On the receiving account fill in **Partner Code**,
   **Access Key** and **Secret Key**. Keep **MoMo Sandbox** ticked until MoMo gives you the production account.
2. Nothing to register at MoMo: the account's **Webhook URL** (``<web.base.url>/vn_pay/momo/<account id>/ipn``, public
   HTTPS) is sent to MoMo with every payment request, so each store account has its own.
3. **Payment Type** of the account:

   =================  =====================================================================================
   Value              What the cashier shows
   =================  =====================================================================================
   MoMo wallet        The QR of the MoMo app (default; needs the MoMo app to scan).
   Domestic ATM card  The QR of MoMo's web payment page, which a phone camera opens.
   Credit card        The same, for card payment. The card types must be enabled by MoMo for your partner
                      code and are meant for tests without the MoMo test app.
   =================  =====================================================================================

4. For production, untick **MoMo Sandbox**. If MoMo gives other addresses, put them in **MoMo API URL**.

Before production
-----------------

The signatures and fields follow MoMo's official sample code, but the app has not been run against the MoMo sandbox or
a production account end to end. Test one payment on the sandbox, then one with a **small real amount**, on a separate
receiving account and Point of Sale, and watch *VN QR Payments*.

How it behaves
--------------

* If the IPN is lost, the customer's return from MoMo (signed) or the query API (every 2 minutes) records the payment;
  **Check payment status** asks at once.
* MoMo cannot revoke a payment. After the cashier cancels, MoMo keeps the QR valid until it expires; a customer who still
  pays is recorded as **Mismatch** and the cashier is alerted.
* MoMo's result codes 1002 (refused by the issuer), 1003 (cancelled), 1005 (expired), 1006 (refused by the customer)
  and 1007 (account missing or inactive) close the payment as cancelled: show a new QR.
* **Refunds** are sent through MoMo (full or partial, minimum 1,000 VND, from the paid QR of the original order). Result
  code 0 confirms the refund. 7000 or 7002 means MoMo is still processing: that refund stays **pending** in *VN QR
  Refunds* and the module does not yet poll its outcome, so check the MoMo portal and close it by hand. A refusal
  lets the cashier transfer by hand.

Troubleshooting
---------------

Common problems are in the base guide. MoMo specifics:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - *MoMo refused the payment: <message> (code N)* when the QR is created
     - MoMo rejected the request: partner code, keys, amount, or the payment type is not enabled for your partner code.
     - Look up code N in MoMo's documentation and check the keys, the sandbox switch and the payment type.
   * - *MoMo is not reachable: ...*
     - The server cannot call MoMo (some sandbox hosts refuse cloud servers).
     - Check outbound HTTPS and the API URL; on the sandbox try from another network.
   * - Customer's phone camera does not open the QR
     - The wallet QR is for the scanner inside the MoMo app.
     - Use the MoMo app, or switch **Payment Type** to a card type (if MoMo enabled it).
   * - Sandbox QR does not work in the MoMo app
     - The sandbox needs the MoMo test app.
     - Use the test app.
   * - Log: *MoMo IPN with a bad signature*
     - Access key or secret key on the account is not the partner's.
     - Copy the keys again from MoMo.
   * - Refund stays pending
     - MoMo answered 7000 / 7002.
     - Check the refund in the MoMo portal.

Support: minhhong.erp@gmail.com. Not an official product of MoMo.

POS Vietnam QR Pay: user guide
==============================

This guide is for the people who install and run the app: the administrator who sets it up and the store
managers and cashiers who use it. It covers the parts every provider adapter shares. Each adapter
(PayOS, SePay, Casso, VNPay, MoMo, ZaloPay) has its own guide for the steps at the provider and for its own problems.

.. contents::
   :local:
   :depth: 1

How a QR payment works
----------------------

1. The cashier picks a payment method whose *Integrate with* is **Vietnam QR (webhook)**.
2. The POS asks Odoo for a payment (an *intent*) and shows its QR, on the cashier screen and on the customer display.
3. The customer pays. The provider calls your Odoo (webhook, IPN or callback); the call is authenticated and the intent
   becomes **Paid**. The POS then completes the payment line by itself. The cashier cannot mark a QR line as paid.

If the provider's call never arrives, three safety nets close the gap: the POS asks Odoo for the state (every 3 s during
the first minute, then every 10 s), the cashier can press **Check payment status**, and a scheduled action
(every 2 minutes) asks the provider about pending payments.

Which adapter fits
------------------

==========  ==================================  ============================  ================
Adapter     What the customer scans             What confirms the payment     Refund from POS
==========  ==================================  ============================  ================
PayOS       PayOS QR (bank transfer)            PayOS webhook                 Manual transfer
SePay       VietQR built by Odoo                SePay webhook (bank feed)     Manual transfer
Casso       VietQR built by Odoo                Casso Webhook V2 (bank feed)  Manual transfer
VNPay       Link to the VNPay payment page      VNPay IPN                     Through VNPay
MoMo        MoMo wallet QR                      MoMo IPN                      Through MoMo
ZaloPay     NAPAS VietQR from ZaloPay           ZaloPay callback              Through ZaloPay
==========  ==================================  ============================  ================

SePay and Casso do not create payments: they watch your bank account and report every incoming transfer, and Odoo
matches it to the QR by a payment code in the transfer memo. PayOS, VNPay, MoMo and ZaloPay create a payment for each
sale.

Before you install
------------------

* Odoo 19.0 with Point of Sale, Community or Enterprise, self-hosted or Odoo.sh. Odoo Online does not allow
  third-party apps.
* The Python library ``qrcode`` on the server: ``pip install qrcode`` (on Odoo.sh, add it to ``requirements.txt``).
  The QR image is drawn on the server.
* ``web.base.url`` (*Settings > Technical > System Parameters*) must be your public **HTTPS** address. The provider
  calls ``<web.base.url>/vn_pay/...``. Check it opens from outside your network.
* If Odoo runs behind a reverse proxy, the proxy must forward the ``/vn_pay/`` paths without a login page, a bot
  challenge or an IP filter in front of them (the calls come from the provider's servers), and Odoo must know it is
  behind a proxy (``proxy_mode = True``).
* With several databases on one Odoo, set ``--db-filter`` (or ``dbfilter``): the webhook route is public and cannot
  choose a database.
* The POS currency (company or POS journal) must be VND. Amounts are whole dong.
* The scheduled actions *Vietnam QR Payment: poll pending intents*, *poll pending refunds* and *compare refunds with
  refund orders* must stay active
  (*Settings > Technical > Scheduled Actions*).
* Install the adapter and this app at the same release. An adapter refuses to load on an older base app and says
  so in the log: update the base first, then restart Odoo.

Set up a store
--------------

Quick way (Administrators)
~~~~~~~~~~~~~~~~~~~~~~~~~~

*Point of Sale > Configuration > VN QR Quick Setup*:

==========================  ===================================================================================
Field                       Use
==========================  ===================================================================================
Provider                    The adapter you installed.
Store Name                  Names the new receiving account and the new Point of Sale.
Existing Account            Leave empty for a new store. Pick one to add that account to another Point of Sale.
Point of Sale               Leave empty to create one named after the store, or pick an existing one.
Bank Journal                Where the QR payments are booked. Must be a bank journal.
Payment Method Name         What the cashier sees on the payment screen.
==========================  ===================================================================================

Press the button: Odoo creates the receiving account, the payment method and the link to the Point of Sale, then opens
the new account so you can enter the provider keys (they are not on the wizard). Three things to know:

* A Point of Sale with an **open session** cannot get a new payment method (Odoo core rule): close the session first.
* A new Point of Sale created by the wizard gets only the method it just made, not the QR methods of other stores.
* Choosing an existing account adds the payment method it already has to the Point of Sale; a method is created only
  for an account that has none.

By hand
~~~~~~~

1. *Point of Sale > Configuration > VN QR Receiving Accounts* (Administrators): create an account, pick the provider,
   fill in the keys. Save: the **Webhook URL** field is then filled (provider steps are in the adapter guide).
   Press **Check Connection**: without a payment, it tells whether the webhook URL is a public HTTPS address and
   whether the provider accepts the keys. The verdict stays on the form; run it again after every change of keys,
   mode or ``web.base.url``.
2. *Point of Sale > Configuration > Payment Methods*: create a method, journal of type bank, *Integration* =
   **Terminal**, *Integrate with* = **Vietnam QR (webhook)**, *Receiving Account* = the account of step 1.
3. Add the method to the Point of Sale (its settings, *Payment* section).

Several stores
--------------

Model each store like this:

* one **receiving account** per store (or per provider channel or terminal),
* one **payment method** per account,
* one **Point of Sale** per store, holding only its own QR method.

The provider keys live on the account, so two stores never share keys by accident, and every payment is listed under
its own account in *Point of Sale > Reporting > VN QR Payments* (group by *Receiving Account*).

What the provider allows decides how many accounts you need: a PayOS channel and a VNPay terminal each hold one
webhook or IPN address, so give each store its own channel or terminal (the account's Webhook URL carries the account
id, except for VNPay). SePay and Casso report the bank accounts you link; each Odoo account matches its own account number.

Who sees what
~~~~~~~~~~~~~

Odoo's Point of Sale rules separate companies, not stores of one company. Without further setup, every POS user of
the company can see the QR takings and refunds of every store. To keep a store's money to its own staff, fill
**Restricted to Users** on its receiving account:

* Only those users and Administrators then see the account, its payments and its refunds, and can create, check, cancel or
  refund QR payments on it. POS managers who are not on the list lose access too.
* The same users alone can put the account on a payment method or take it off.
* An empty list means no restriction.
* A cashier off the list who picks that store's QR method gets *You are not allowed to use this receiving account.*
* Opening a session and cash payments stay open to every user of the company: Odoo has no per-store user rule.

Menus: the accounts and the Quick Setup are for Administrators; *VN QR Payments* and *VN QR Refunds* (under
*Reporting*) are for POS managers.

Daily use
---------

* The cashier presses the QR payment method; the dialog shows the QR and *Waiting for the customer's payment*.
  The customer display shows the same QR.
* **Check payment status** asks the provider at once: use it when the customer says they paid and nothing moved.
* **Cancel payment** (or closing the dialog with Esc) closes the intent. Banks and wallets cannot revoke a shown QR:
  money that still arrives is kept as **Mismatch** and the cashier is alerted with the order reference.
* Reloading the browser (F5) during a payment re-attaches to the same QR: no second QR, no second charge.
* After 20 minutes the POS stops waiting on that line; the cron closes an intent still pending after 30 minutes.
* **Refunds.** A refund line on a VNPay, MoMo or ZaloPay method is sent through the provider. On PayOS, SePay and Casso
  the POS asks the cashier to transfer the money back and confirm. If a gateway refuses, the same dialog offers the manual
  transfer. Either way, the confirmation is kept as a refund in state *Done by hand* (who confirmed it) and noted on the
  original order. Odoo does not see the bank transfer: it records what the cashier confirmed.
* **Refund review.** Six hours after a refund (time for an offline POS to sync), a cron compares it with the refund
  order: a refund that no refund order holds, or whose refund order shows another amount or refunds another order, is
  flagged *Needs review* in *VN QR Refunds*, noted on the original order, and given as a to-do on the POS session to
  each POS manager of the company. A refund order synced later clears the flag.

Reading the reports
-------------------

*Point of Sale > Reporting > VN QR Payments*:

===========  =============================================================================================
State        Meaning
===========  =============================================================================================
Pending      QR shown, no money seen yet.
Paid         The exact amount arrived. The order can be completed.
Mismatch     Money arrived but not as expected: wrong amount, a second transfer on the same QR, or money
             after the QR was cancelled or expired. Needs a person (see below).
Cancelled    The cashier cancelled, or the provider said so.
Expired      Still pending after 30 minutes.
===========  =============================================================================================

Cancelled and expired payments are asked about again every 6 hours for 3 days, so a lost webhook cannot hide a payment.

*VN QR Refunds* lists refunds; the filter **To check** shows the pending and failed ones. A refund the gateway accepted
stays *pending* until the provider confirms it. *Done by hand* is a transfer the cashier confirmed. *VN QR Payments* shows
how much of each payment was refunded.

Handling a Mismatch
~~~~~~~~~~~~~~~~~~~

1. Open the payment: compare *Paid Amount* with *Amount*.
2. Check the provider's dashboard or your bank statement for the same transfer.
3. Decide with the customer: refund the difference or the whole transfer by hand, or ask for the rest on a new QR.
   The module never accepts a wrong amount on its own.

Troubleshooting
---------------

Messages are shown as written; the cashier sees them in a dialog.

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - *This payment method is not configured for Vietnam QR.*
     - The method has no receiving account, or *Integrate with* is not Vietnam QR.
     - Open the method: set *Integrate with* to Vietnam QR and pick the account.
   * - *Vietnam QR payments require the Point of Sale currency to be VND.*
     - The POS currency is not VND.
     - Use a VND company or journal for the POS.
   * - *This payment method is not available on this Point of Sale.*
     - The method is not in this POS's payment methods.
     - Add it under the POS's payment methods.
   * - *You are not allowed to use this receiving account.*
     - The account is restricted to users and this user is not on the list.
     - Add the user to *Restricted to Users* or use the right store's POS.
   * - *Only Point of Sale users can use this.*
     - The user is not in the Point of Sale *User* group.
     - Give the user the POS *User* role.
   * - Odoo refuses to save the payment method, or the wizard fails on a POS
     - A session is open on that POS (Odoo core rule).
     - Close the session, change the method, reopen.
   * - *<Provider> is not reachable: ...* when the QR is created
     - Odoo cannot reach the provider's API (firewall, DNS, provider down).
     - Check outbound HTTPS from the server and the provider's status page; try again.
   * - *Order X: the QR payment of N has no confirmed transfer.*
     - Validating before the transfer was confirmed, or the amount changed.
     - Wait for Paid, press *Check payment status*, or choose another method.
   * - The customer paid, the POS still shows the QR
     - The provider's call did not reach Odoo.
     - Press *Check payment status*. Look in *VN QR Payments* to see whether the state moved. Check ``web.base.url``, HTTPS, the reverse proxy and ``dbfilter`` (see *Before you install*). Check the scheduled action is active.
   * - Provider says it delivered the webhook, Odoo log shows *VN payment webhook with a bad signature for account N*
     - The signature or key does not match (HTTP 401).
     - Compare the secret on the account with the provider's (copy it again, no spaces).
   * - Provider gets 404 from the webhook URL
     - Wrong account id or provider in the URL, or the request reached another database.
     - Copy the *Webhook URL* from the account again; set ``dbfilter``.
   * - Provider gets 400 from the webhook URL
     - The body was not a JSON object.
     - Check the webhook is set to send JSON.
   * - Payment shows **Mismatch**
     - Wrong amount, a second transfer, or money after cancel or expiry.
     - See *Handling a Mismatch* above.
   * - Payment shows **Expired** but the customer paid
     - The provider's call and the polls did not find it in time.
     - Press *Check payment status* on the payment, or wait: expired payments are re-checked for 3 days.
   * - QR cannot be built: the app does not install, or the QR is empty
     - The ``qrcode`` library is missing.
     - ``pip install qrcode``, restart Odoo.
   * - Adapter does not load, log says it needs ``pos_payment_vn_base`` >= ...
     - The adapter is newer than the base app.
     - Update the base app to the same release, restart Odoo.

To test a webhook URL without a real payment, call it from a terminal. An unsigned body must be refused, which proves the
route, the database and the account id are right (the exact check depends on the adapter; see its guide)::

   curl -i -X POST https://<your-odoo>/vn_pay/<provider>/<account id>/webhook -d '{}'
   # 401: right database and account, signature refused (expected)
   # 404: wrong account id, wrong provider or wrong database

Going live
----------

1. Test the whole flow (QR, payment, cancel, retry) with a **small amount** on a separate receiving account or POS.
2. Replace sandbox keys and addresses with production ones, then press **Check Connection**; keep the test account
   for later.
3. Make sure the provider has the production webhook URL (or, for MoMo and ZaloPay, that ``web.base.url`` is the
   production address).
4. Take a first real payment and check it in *VN QR Payments*.

Not affiliated with any payment provider. Support: minhhong.erp@gmail.com

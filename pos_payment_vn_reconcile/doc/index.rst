POS VN QR Pay: Bank Reconciliation user guide
=============================================

Accountants no longer reconcile QR transfers by hand: a paid QR payment (PayOS, SePay, Casso) is matched with the bank
statement line of the same transfer, and that line is reconciled with the payment the POS session booked on the
outstanding account.

.. contents::
   :local:
   :depth: 1

What you need
-------------

* *POS Vietnam QR Pay* and at least one transfer adapter (PayOS, SePay or Casso).
* Bank statement lines in Odoo for the journal of the QR payment method: a bank feed or a statement file import. This
  app creates no statement lines.
* The POS session closed: the outstanding payment it matches only exists once the session is closed.

How it works
------------

1. Every transfer carries a unique code in its memo (SePay and Casso: your prefix plus a random code; PayOS: ``POS``
   plus the last 6 digits of the order code).
2. A scheduled action (every 30 minutes) and the **Reconcile with bank statement** action of *Point of Sale > Reporting >
   VN QR Payments* look at every paid QR payment not yet matched.
3. A statement line is a match when it is on the journal of the payment method, has exactly the paid amount, is not
   reconciled, is dated at most a day before the payment, and its label, reference or transaction details contain the code
   (case, spaces and punctuation are ignored, because banks change them).
4. The line is reconciled with the session's outstanding payment (*Combine ... POS payments from ...*, or the
   per-customer entry with *Identify Customer*). A session books one entry for all its QR payments, so each statement
   line reconciles a part of it; the payment turns *Paid* when the last part arrives.

The matched line is shown on the QR payment (*Bank Statement Line*, *Reconciled*).

Use
---

Nothing to configure. Import or sync the bank statement and close the POS session; the scheduled action does the rest.
To run it at once, open *Point of Sale > Reporting > VN QR Payments*, filter on **Not on a bank statement**, select the
payments and choose *Actions > Reconcile with bank statement*.

What is left to the accountant
------------------------------

Nothing is guessed:

* two statement lines that both fit one payment (same code and amount),
* a different amount,
* a missing code (a bank that removes or rewrites the memo code),
* refunds, which are not covered,
* website payments (see below) and MoMo, VNPay and ZaloPay settlements (see below), which this app does not handle.

Odoo Enterprise reconciles through its own bank reconciliation code and Community through the standard journal item
reconciliation; both leave the same entries. This app has not yet been run against a real bank feed.

Website payments
----------------

Website payments (``payment_vn_*``) need no extra app on **Odoo Enterprise**. Odoo records one payment per order with the
memo ``<order> - <transfer code>``, on the outstanding account of the payment method line, and the standard scheduled
action *Try to reconcile automatically your statement lines* (Accounting) reconciles it with the statement line whose
**label** contains the transfer code (the code must be longer than 5 characters and appear once; the reference and
transaction details are not read). Check that the payment method line of the provider has an outstanding account.
Odoo Community has no automatic reconciliation: reconcile the journal items by hand.

MoMo, VNPay and ZaloPay settlements
-----------------------------------

These providers pay the merchant later, in one lump that usually covers several sessions and may be net of a fee, and the
lump carries no code of the QR payments. Nothing matches it automatically, so reconcile it by hand:

1. Close the POS sessions it covers. Each leaves a *Combine <method> POS payments from <session>* entry on the
   outstanding account.
2. Enterprise: open the statement line in *Bank Reconciliation*, add those entries so that their total equals the lump,
   and book a difference (the provider's fee) with a reconcile model such as *Bank Fees*. Community: reconcile the
   outstanding entries with the statement line from the journal items.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - Symptom
     - Cause
     - What to do
   * - A paid QR payment is not reconciled
     - The session is still open.
     - Close the session; the next run picks it up.
   * - A paid QR payment is not reconciled
     - No statement line with the exact amount and the code on the payment method's journal.
     - Check the bank line: label, amount, journal, date (at most a day before the payment).
   * - Two lines fit one payment
     - Same code and amount twice.
     - Reconcile by hand.

Support: minhhong.erp@gmail.com

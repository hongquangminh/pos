# POS VN QR Pay: Bank Reconciliation

Accountants no longer reconcile QR transfers by hand. A paid QR payment (PayOS, SePay, Casso) is matched with the bank statement line of the same transfer, and that line is reconciled with the payment the POS session booked on the outstanding account when it was closed.

- Version: 20.0.1.0.5 · License: OPL-1 (see `LICENSE`) · Author: M4X Solutions (https://m4x.id.vn)
- User guide (how it matches, what is left to the accountant, troubleshooting): `doc/index.rst`, also meant for the Documentation tab of the Odoo Apps page

## How it works

1. The customer's transfer carries a unique memo code (SePay/Casso: `POS` + random code; PayOS: `POS` + the last 6 digits of the order code). The bank feed or statement import turns the transfer into an `account.bank.statement.line` whose label contains that code.
2. A cron (every 30 min) and the *Reconcile with bank statement* action of *Point of Sale > Reporting > VN QR Payments* look at every paid QR payment not yet matched. A statement line is a match when it is on the journal of the payment method, has exactly the paid amount, is not reconciled, is dated at most a day before the payment, and its label, reference or transaction details contain the code (case, spaces and punctuation are ignored: banks change them).
3. The line is reconciled with the session's outstanding payment (*Combine ... POS payments from ...*, or the per-customer entry with *Identify Customer*). A session books one entry for all its QR payments, so each statement line reconciles a part of it; the payment turns *Paid* when the last part arrives.

The matched line is shown on the QR payment (*Bank Statement Line*, *Reconciled*).

## What it does not do

- It only reconciles after the POS session is closed (that is when the outstanding payment exists); the cron retries until then.
- Two statement lines that both fit one payment (same code and amount), a different amount, or a missing code are left for the accountant: nothing is guessed.
- It does not create statement lines: they come from your bank feed or a file import.
- Refunds are not covered.
- Website payments (`payment_vn_*`) need no extra app on Odoo Enterprise: see *Website payments* in `doc/index.rst`.
- MoMo, VNPay and ZaloPay settle to the merchant in one lump later; see *MoMo, VNPay and ZaloPay settlements* in `doc/index.rst` for the manual reconciliation.
- Odoo Enterprise reconciles through its own bank reconciliation code (`set_line_bank_statement_line`); Community uses the standard journal item reconciliation. Both leave the same entries.

## Known issues

- Not yet run against a real bank feed: a bank that removes or rewrites the memo code leaves the line for manual reconciliation.

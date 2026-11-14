# Vietnam Bank List (`l10n_vn_bank_list`)

53 Vietnamese banks as `res.bank` records, each with its **NAPAS BIN** (6 digits) in the *Bank Identifier Code* field, country Vietnam.

- Version: 20.0.1.0.2 · License: LGPL-3 · Author: M4X Solutions (https://m4x.id.vn)
- Support: minhhong.erp@gmail.com

## Why

Odoo 20 builds the Vietnamese VietQR (`l10n_vn` + `account_qr_code_emv`) from the bank account's `bank_bic`, and refuses to generate the QR when it is empty. For Vietnam that field must hold the bank's **NAPAS BIN** (e.g. `970436` for Vietcombank), not the SWIFT code. A fresh database has no bank at all, so every account needs the BIN typed by hand. Install this module, then pick the bank on the account: invoice QR codes, the POS *Bank App (QR Code)* method and the bank selectors of your own modules work out of the box.

## Install

Depends on `base` only. No Python dependency. Install it from Apps; nothing to configure.

## What is loaded

- Name = the short name banks and payment providers use (`Vietcombank`, `MBBank`, `Techcombank`...), shown as `Vietcombank - 970436`.
- Commercial banks, digital banks (CAKE, Ubank, Timo, Vikki, PVcomBank Pay...) and foreign-bank subsidiaries that accept NAPAS transfers. E-wallets (MoMo, ZaloPay...) and finance companies are not banks and are left out.
- Records use the BIN in their external id (`l10n_vn_bank_list.bank_970436`) and are loaded with `noupdate`: your edits survive a module update, and new banks added by a later version are created.
- If you already created some of these banks by hand, you will get a duplicate: archive yours (accounts that point to it keep working) or set the BIN on the right one and delete the other.

## Data source

BINs and short names come from the public VietQR bank list (`api.vietqr.io/v2/banks`, entries marked as supporting transfer or lookup), checked on 2026-11-08. They are facts published by NAPAS. Nothing is fetched at runtime. Mergers, rebrandings and new digital banks happen: check the BIN with your bank before going live, and report a wrong or missing bank to the support address.

## Setup the QR (short)

1. *Contacts > Configuration > Bank Accounts* (or the account on your company): pick the bank, set *QR Code Type* (Bank Account), *Proxy Value* (account number) and tick *Include Reference*.
2. The company address needs a city or state (VietQR merchant city).
3. Currency VND.

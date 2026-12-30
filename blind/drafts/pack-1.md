# Retail bank database: query guide

## Accounts and people

- DATA: `acct_mst` has one row per account (4,500). `open_dt` is the opening date, 1993-01-01 to 1997-12-29.
- EVIDENCE: `acct_mst.area_no` is the branch district and `cust.area_no` is where the customer lives (old note; the "Holders outside branch district" query compares the two).
- EVIDENCE: `stmt_cyc` is the statement cycle: `OPLATA MIESIECZNA` is monthly and `OPLATA TYGODNIOWA` is weekly ("Monthly statement run", "Weekly statement run").
- ASK: What triggers a statement for `OPLATA PO OBROCIE` (93 accounts)? No query or note covers it.
- ASK: Why do account openings stop in December 1997 when the ledger runs to 1998-12-31?
- DATA: `cust` has one row per customer (5,369), with `sex` (F/M) and `birth_dt`.
- DATA: `cust_acct` links customers to accounts. It has 4,500 `HOLDER` and 869 `AUTHORISED` rows, so joining it without a `role` filter inflates account counts.
- DATA: The old note is wrong that every account has an `AUTHORISED` user: 869 rows cannot cover 4,500 accounts.
- EVIDENCE: `HOLDER` is the person named on the return (old note), and `AUTHORISED` is a second user ("Second users by branch district").
- DATA: `plastic` holds 892 cards: `tier` (classic, gold, junior) and `issue_dt`. It joins through `link_no` to `cust_acct`, so a card belongs to a customer-account link. No link has more than one card.

## Loans: `credit`

- DATA: There are 682 loans, at most one per account. `appr_dt` is the approval date, `amt` the loan amount and `instal` the instalment.
- DATA: `term` is in months, not years as the old note says. Values are 12 to 60, and mean `amt` divided by mean `term` is close to mean `instal`.
- EVIDENCE: `st_cd` `M` means paid off ("Paid off loans") and `R` means live and in arrears ("Live loans in arrears").
- ASK: What do `st_cd` `K` (403 loans) and `T` (31 loans) mean?
- EVIDENCE: "Loan book, 1998 close" has no status or date filter, so its overall total includes paid-off (`M`) loans.
- DATA: `st_cd` has no status date, so status history cannot be rebuilt from this table.

## Transactions: `ledger`

- DATA: There are 1,056,320 entries, dated 1993-01-01 to 1998-12-31. `amt` is never negative, so direction comes from `dir_cd`.
- EVIDENCE: `WPLYW` is money in; `WYDATEK` and `WYPLATA` are both money out ("Net movement by month"). Filtering on `WYDATEK` alone misses 16,666 outgoing rows.
- ASK: Why do those 16,666 rows have `dir_cd` `WYPLATA` instead of `WYDATEK`? All have `mode_cd` `WYPLATA` and no purpose or counterparty bank.
- EVIDENCE: `mode_cd` `WPLATA` is cash paid in ("Cash paid in").
- DATA: `PRZELEW Z KONTA` (transfer from an account) is always incoming, and `PRZELEW NA KONTO` (transfer to an account) is always outgoing.
- DATA: `mode_cd` `WYPLATA` is withdrawal and `WYPLATA KARTA` is card withdrawal, from the Polish wording. `WYPLATA` also carries 155,832 `USLUGI` and 1,577 `ODSETKI KARNE` rows, so do not treat it all as customer withdrawals.
- DATA: `mode_cd` is NULL on exactly the 183,114 `ODSETKI` (interest) rows, all incoming.
- EVIDENCE: `purp_cd` `EMERYTURA` is pension ("Pension credits") and `USLUGI` is statement fees ("Statement fees").
- DATA: From the Polish wording, `KREDYT` is loan and `ODSETKI KARNE` is penalty interest. Both appear only on outgoing rows.
- ASK: What exactly do `GOSP` and `SKLADKA` cover?
- DATA: Missing purposes take two forms: NULL (481,881) and a single space (53,433). Use `NULLIF(TRIM(purp_cd), '')` to combine them.
- ASK: Does the single space mean something different from NULL?
- ASK: Is `bal` the balance before or after the entry? The old note says before, but "Overdrawn at December close" uses the last entry's `bal` as the closing balance, which implies after.
- DATA: `cp_bank` and `cp_acct` are the counterparty bank and account. At least 21,881 rows have an account but no bank, and `cp_acct` can be 0.
- ASK: What do `cp_acct` = 0 and an account without a bank mean?

## Standing orders: `stand_instr`

- EVIDENCE: These 6,471 rows are instructions, not payments; use `ledger` for completed payments (old note).
- DATA: `to_bank`, `to_acct` and `amt` give the destination and amount. There are no date, frequency or status columns.
- DATA: `purp_cd` uses an empty string for missing (1,379 rows), unlike `ledger`. `DZIERZAWA` (lease) appears here but never in `ledger`.

## Districts: `area_ref`

- EVIDENCE: `X9` is district name ("Branch district totals"), `X4` region ("Monthly new accounts by region") and `X13` population ("Largest districts by population").
- EVIDENCE: `X8` is urban share ("Urban share, top ten") and `X3` is salary ("District salaries").
- EVIDENCE: `X14` is 1995 unemployment and `X7` is 1996 ("Unemployment, 1995 vs 1996").
- ASK: What are `X1`, `X2`, `X5`, `X6`, `X10`, `X11`, `X12` and `X15`?
- DATA: `X2`, `X6`, `X11` and `X13` are numbers stored as text. Cast them before sorting or comparing.
- DATA: Jesenik (69) has NULL in `X5` and `X14`.

## General

- DATA: Dates are ISO text, so string comparison and `substr` work.
- DATA: Key numbers have gaps, so never use a maximum key as a row count.
- ASK: What currency are the amounts in, and what period does `X3` cover?
# What the bank database means

One page for anyone, or any agent, who queries this database. It covers a Czech retail bank from 1993-01-01 to 1998-12-31. Amounts are in Czech koruna.

## How things connect

- A **cust** row is a person. An **acct_mst** row is an account and belongs to a branch. `cust_acct` links the two.
- Each account has exactly one HOLDER in `cust_acct`. Some also have one AUTHORISED, a second person who may use the account.
- Each client is linked to one account.
- A **credit** row is a loan. It belongs to an account, and an account has at most one. A **plastic** row is a card. It belongs to a `cust_acct` row, and only holders have cards.
- A district (**area_ref**) is used in two ways. `acct_mst.area_no` is where the branch is. `cust.area_no` is where the person lives. They differ for about 9% of account holders.

## Tables and codes

**acct_mst**: `open_dt` is the opening date. `stmt_cyc` is how often statements are issued.
- OPLATA MIESIECZNA: monthly. OPLATA TYGODNIOWA: weekly. OPLATA PO OBROCIE: after each transaction.

**credit**: `appr_dt` is the approval date, `term` is in months, `instal` is the monthly payment. `amt` equals `instal` times `term`.
- `st_cd` is the state at the end of 1998, not at an earlier date.
- M: finished, paid off. T: finished, not paid. K: running, no problems. R: running, client in debt.

**ledger**: one row per transaction. `amt` is never negative, so direction comes from `dir_cd`. `bal` is the balance after the transaction and can be negative.
- `dir_cd` WPLYW: money in. `dir_cd` WYDATEK: money out. `dir_cd` WYPLATA: also money out.
- `mode_cd` WPLATA: cash paid in. PRZELEW Z KONTA: transfer from another bank. PRZELEW NA KONTO: transfer to another bank. WYPLATA KARTA: card withdrawal. WYPLATA: cash withdrawal, also used for bank charges. NULL: interest credited.
- `purp_cd` is the purpose. GOSP: household payment. SKLADKA: insurance. KREDYT: loan payment. USLUGI: statement fee. EMERYTURA: pension. ODSETKI: interest credited to the client. ODSETKI KARNE: penalty interest charged to the client.
- No purpose is stored as NULL or as a single space.
- `cp_bank` and `cp_acct` identify the other party on transfers. `cp_acct` 0 or NULL means there is none.

**stand_instr**: standing orders, which are instructions to pay and not payments made. `to_bank` and `to_acct` identify the receiver. `purp_cd` uses the codes above, plus DZIERZAWA (leasing). No purpose is an empty string.

**plastic**: `tier` is junior, classic or gold. `issue_dt` is the issue date.

**cust**: `sex` is F or M. `birth_dt` is the date of birth.

**area_ref**: public statistics, one row per district.
- X9: district name. X4: region. X13: inhabitants.
- X2, X11, X6 and X15: number of municipalities with under 500, 500 to 1,999, 2,000 to 9,999, and over 10,000 inhabitants. X1: number of cities.
- X8: urban inhabitants, percent. X3: average salary. X14 and X7: unemployment rate in 1995 and 1996, percent.
- X12: entrepreneurs per 1,000 inhabitants. X5 and X10: crimes in 1995 and 1996.
- X13, X2, X11 and X6 are numbers stored as text, so convert them before you sort or compare.
- Jesenik has no 1995 figures (X14 and X5 are NULL).

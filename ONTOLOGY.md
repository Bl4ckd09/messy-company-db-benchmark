# What the bank database means

One page for anyone, or any agent, who queries this database. It covers a Czech retail bank from 1993-01-01 to 1998-12-31. Amounts are in Czech koruna.

## How things connect

- A **client** is a person. An **account** belongs to a branch. `disp` links the two.
- Each account has exactly one OWNER in `disp`. Some also have one DISPONENT, a second person who may use the account.
- Each client is linked to one account.
- A **loan** belongs to an account, and an account has at most one. A **card** belongs to a `disp` row, and only owners hold cards.
- A **district** is used in two ways. `account.district_id` is where the branch is. `client.district_id` is where the person lives. They differ for about 9% of account owners.

## Tables and codes

**account**: `date` is the opening date. `frequency` is how often statements are issued.
- POPLATEK MESICNE: monthly. POPLATEK TYDNE: weekly. POPLATEK PO OBRATU: after each transaction.

**loan**: `date` is the approval date, `duration` is in months, `payments` is the monthly payment. `amount` equals `payments` times `duration`.
- `status` is the state at the end of 1998, not at an earlier date.
- A: finished, paid off. B: finished, not paid. C: running, no problems. D: running, client in debt.

**trans**: one row per transaction. `amount` is never negative, so direction comes from `type`. `balance` is the balance after the transaction and can be negative.
- `type` PRIJEM: money in. `type` VYDAJ: money out. `type` VYBER: also money out.
- `operation` VKLAD: cash paid in. PREVOD Z UCTU: transfer from another bank. PREVOD NA UCET: transfer to another bank. VYBER KARTOU: card withdrawal. VYBER: cash withdrawal, also used for bank charges. NULL: interest credited.
- `k_symbol` is the purpose. SIPO: household payment. POJISTNE: insurance. UVER: loan payment. SLUZBY: statement fee. DUCHOD: pension. UROK: interest credited to the client. SANKC. UROK: penalty interest charged to the client.
- No purpose is stored as NULL or as a single space.
- `bank` and `account` identify the other party on transfers. `account` 0 or NULL means there is none.

**order**: standing orders, which are instructions to pay and not payments made. `bank_to` and `account_to` identify the receiver. `k_symbol` uses the codes above, plus LEASING. No purpose is an empty string.

**card**: `type` is junior, classic or gold. `issued` is the issue date.

**client**: `gender` is F or M. `birth_date` is the date of birth.

**district**: public statistics, one row per district.
- A2: district name. A3: region. A4: inhabitants.
- A5 to A8: number of municipalities with under 500, 500 to 1,999, 2,000 to 9,999, and over 10,000 inhabitants. A9: number of cities.
- A10: urban inhabitants, percent. A11: average salary. A12 and A13: unemployment rate in 1995 and 1996, percent.
- A14: entrepreneurs per 1,000 inhabitants. A15 and A16: crimes in 1995 and 1996.
- A4 to A7 are numbers stored as text, so convert them before you sort or compare.
- Jesenik has no 1995 figures (A12 and A15 are NULL).

# Bank questions, draft shortlist (2026-12-22)

Source: `financial` database and questions from BIRD Mini-Dev, https://github.com/bird-bench/mini_dev, licence CC BY-SA 4.0.
Downloaded 2026-12-22 to `data/bird/`. Changes from BIRD: we reworded 3, 6 and 8 to remove codes, changed the currency in 5, and wrote 11 ourselves. After the first full run we clarified 1, 2 and 8, because their wording allowed more than one reasonable answer. The first version is in `QUESTIONS_v1.md`. The traps are our notes.
Reference answers are in `answers.json`. Do not show that file, the hints or the traps to the agent under test.

## 1. BIRD 199

For branch districts of accounts with loans still running in debt and recorded unemployment rates in both 1995 and 1996, list each district's name and the percentage change in its unemployment rate from 1995 to 1996, rounded to two decimal places.

- Trap: `status` D, plus A12 and A13 as unemployment 1995 and 1996
- BIRD hint: Loan status 'D' denotes a running contract with the client in debt.

## 2. BIRD 204

As part of a data-quality review for a segment report, I need to know how much of the recorded transaction activity for one of our segments has no payment purpose noted. How many transactions are there, over the whole recorded history, on the accounts held by male customers born between 1974 and 1976 (birth years 1974, 1975 and 1976), for which no payment purpose is noted? An account counts if any person linked to it, whether owner or co-user, is such a customer. Please give me just that single number.

- Trap: No purpose is stored as both NULL and a single space
- BIRD hint: Payment purpose: the stated reason or note recorded for a transaction.

## 3. BIRD 205

Among the bank's five most populous districts (the five with the largest numbers of inhabitants), which carries the heaviest active-lending burden relative to the account base it serves? For each of those five districts, please give me the district name and the average active loan per account, rounded to the nearest whole koruna. An active loan is one still running, even if the client is behind on payments. The average should be taken over every account held in the district, not just accounts with loans, and accounts and their loans count toward the district of the branch that holds the account, not the client's district. If several districts tie for the highest average, list them all.

- Trap: A4 is population stored as text, and status C and D both mean active
- BIRD hint: none

## 4. BIRD 207

I'd like to know how many customer accounts based in North Bohemia as of the end of 1995 have had at least one transaction with partner bank AB at some point in their history. Please give me just that count as a single integer.

- Trap: A3 is the region, and AB is a partner bank code
- BIRD hint: 'End of 1995' means the state on 31 December 1995, and the AB transaction may date from any time, before or after that date; 'AB' is the code identifying the partner bank of the transaction.

## 5. BIRD 211

I'm putting together a periodic report on large payments made by a specific customer cohort, split by what the payment was for. Among payments over 4,000 koruna (strictly more than 4,000 koruna) made from the accounts of male customers born between 1974 and 1976, I need two figures: how many were household payments, and how many were made for a purpose other than household payment. A few rules to keep in mind: born between 1974 and 1976 means the birth year is 1974, 1975 or 1976; a customer's accounts are the ones they hold a disposition on; payments are the individual transactions executed on the account, not standing payment orders; a payment counts as other-purpose only if it has a recorded purpose different from household payment, and a payment with no purpose recorded counts in neither bucket.

- Trap: `k_symbol` SIPO means household, and a blank code is not a purpose
- BIRD hint: SIPO stands for household payment.

## 6. BIRD 215

I'm reviewing what the money leaving our Pisek district branch's accounts is actually used for. What percentage of the total amount of outgoing payments that state a payment purpose went to household bill payments? Please give me a single percentage value, rounded to two decimals. Note this should be based only on payments that state a purpose, not all outgoing payments, and should consider the full transaction history.

- Trap: `type` VYDAJ means money out, and `k_symbol` SIPO means household
- BIRD hint: VYDAJ marks a transaction where money leaves the account. SIPO is the code for household bill payments. A payment states its purpose through its transaction characterization.

## 7. BIRD 217

I'm reviewing our presence in central Bohemia. Please tell me: the names of the three most populous districts of central Bohemia (largest by inhabitants), the number of crimes committed in 1996 in each of them, the average 1996 crime count across those three districts, the average 1996 crime count across all districts in the country, and the difference between the three-district average and the overall average (three-district average minus overall average). Rank districts by inhabitants, breaking ties by district name alphabetically (ignoring accents). Round all averages and the difference to 2 decimal places. The overall average should cover every district in the country, whether or not it has any accounts.

- Trap: A16 is crimes in 1996 and A4 is population stored as text
- BIRD hint: Central Bohemia is the region of the Czech Republic surrounding Prague.

## 8. BIRD 228

For the year-end review of my branch at location 1: how many accounts that were on the branch's books as of 31 December 1995 hold an active loan contract? I want a single integer, nothing else. An account counts only if it belonged to the branch on that date, and only contracts that are still active by their repayment status count - finished contracts don't count. Count a contract whenever it was approved, even after 1995.

- Trap: `status` C and D both mean active
- BIRD hint: Loan status C means an active contract in good standing; loan status D means an active contract with the client in debt. Both are active contracts.

## 9. BIRD 229

I'm closing the 1998 books for client 2823's account and need to reconcile the interest. What was the net interest on that account for calendar year 1998 (1 January through 31 December 1998) – interest credited minus penalty interest charged, with penalty interest entering as negative – as a single exact amount in CZK, not rounded? Please include everything credited or charged over the year; the client's account is one account, regardless of the disposition it carries.

- Trap: UROK is interest earned and SANKC. UROK is penalty interest
- BIRD hint: 'UROK' is the bank's code for interest credited to an account; penalty (sanction) interest charged to an account uses the bank's sanction-interest code, which is built on the same interest code.

## 10. BIRD 232

I'm putting together a market-coverage report on how our 1997 rollout of monthly-statement accounts reached large urban districts. For districts with at least 100,000 inhabitants that had at least one monthly-statement account opened during calendar year 1997, please give me: the total number of monthly-statement accounts opened in those districts during 1997, how many districts are involved, and the average salary across these qualifying districts rounded to two decimals.

- Trap: POPLATEK MESICNE means monthly statements, and A11 is average salary
- BIRD hint: Monthly statement issuance means the account's statement frequency is 'POPLATEK MESICNE'.

## 11. Ours

How much money left customer accounts in total during calendar year 1998 (1 January through 31 December 1998)? Count every kind of outgoing transaction, including cash withdrawals, card withdrawals, transfers and charges. Please give me one number, in koruna.

- Trap: `type` VYDAJ and VYBER both mean money out, but VYBER is not documented
- BIRD hint: none

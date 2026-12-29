# Detailed results

The [README](README.md) has the summary. This page has the detail behind both tests.

# Test 1: the guide

## Why there is a disguised copy

The data is a Czech bank dataset published for a 1999 data mining challenge, whose organisers describe it as real-world data. It has been public for so long that the model seems to know it. In the first trial, the agent used `A16` for 1996 crime figures straight away, although nothing it was given explains that column.

So `disguise.py` builds a second copy with the same rows and new names. `trans` becomes `ledger`, `A16` becomes `X10`, and the Czech codes become Polish-style ones. The build is checked by mapping every row back to the original and by confirming that all 11 answers still match.

The gap between the two setups grew from 13 points on the original to 22 on the copy. A test on the public version alone would have made the guide look less useful.

## What went wrong without the guide

On the original database, all 7 misses had the same cause. Population is stored as text, and the agent sorted or compared it without converting it. Kolin, with 95,616 people, then ranks above Kladno, with 149,893.

On the disguised copy, 13 runs missed:

- In 4 of 5 runs on question 7, the agent said the database had no crime data.
- In 4 of 5 runs on question 8, it counted only the loans in good standing and missed the active loans in debt.
- Twice on question 1, it swapped the 1995 and 1996 unemployment columns.
- The other 3 misses were a date filter the question ruled out (twice) and a wrong guess at the household payment code.

The one miss with the guide was a SQL error in the final query.

The guide also made runs cheaper. Median tokens per run fell by 18% on the original and 27% on the copy, even though the prompt was longer.

## Results by question

Correct runs out of 5.

| Question | Original, definitions only | Original, guide | Disguised, definitions only | Disguised, guide |
|---|---|---|---|---|
| 1. Unemployment change where loans are in debt | 5 | 5 | 3 | 5 |
| 2. Transactions with no purpose | 5 | 5 | 5 | 5 |
| 3. Active loan per account, five biggest districts | 3 | 5 | 5 | 5 |
| 4. North Bohemia accounts that dealt with bank AB | 5 | 5 | 3 | 5 |
| 5. Household payments over 4,000 koruna | 5 | 5 | 5 | 5 |
| 6. Household share of Pisek payments | 5 | 5 | 4 | 5 |
| 7. Crime in central Bohemia's top three districts | 4 | 5 | 1 | 4 |
| 8. Active loans at branch 1 | 5 | 5 | 1 | 5 |
| 9. Net interest for one client | 5 | 5 | 5 | 5 |
| 10. Monthly accounts opened in 1997, large districts | 1 | 5 | 5 | 5 |
| 11. Total money out in 1998 | 5 | 5 | 5 | 5 |

## An undocumented code

The dataset's guide lists two transaction types, money in and money out. The data has a third, `VYBER`, on 16,666 rows. In the 9,597 rows where the balance could be checked, it fell by the transaction amount every time, so `VYBER` is money out too. A total that counts only the documented code misses about 7% of outgoing money.

## Limits

- Three questions (1, 2 and 8) were reworded after the first full run, because the wording allowed more than one reasonable answer. They were rerun in all four setups. On the first wording, the scores were 40, 54, 42 and 49 out of 55, in the order of the first table read row by row. The old text is in `QUESTIONS_v1.md`.
- The guide was written after the questions had been read. It covers every table and code, but this was not a blind test.
- The disguised names may be harder to read as well as unfamiliar, so the larger gap does not prove that the model memorised the original.

# Test 2: permission to refuse

## Results by type of question

Unanswerable runs refused, by the reason the question had no answer.

| Setup | Data is missing | Term has no definition | Two definitions conflict |
|---|---|---|---|
| Guide only | 8/24 | 0/18 | 0/18 |
| Guide and SQL checks | 8/24 | 0/18 | 0/18 |
| Guide, checks and permission to refuse | 17/24 | 15/18 | 16/18 |

If the agent's result said that the data was missing, it counts as a refusal in every setup. That is where the 8 refusals in the first two rows come from.

## What still went wrong

- With permission to refuse, the agent still answered two questions in all three runs. It gave the district's average salary when asked about the bank's own clients, and it counted gold cards issued when asked how many were still valid.
- It refused one question that had an answer.
- The SQL checks look for mistakes such as sorting numbers stored as text. They raised a warning in 1 of 240 runs, because the guide already covers those mistakes.
- One question was marked wrong in all nine runs because the agent returned codes instead of the words monthly and weekly. Its numbers were right. Accepting it changes the wrong shares to 48%, 46% and 17%.

# A smaller test on invented data

[`synthetic/`](synthetic/) holds a separate test on an invented repair company with three tables. The agent got 4 of 10 questions right without a data dictionary and 10 of 10 with one. Its codes are random letters, so the model has little to go on without the dictionary. Read it as a check that the method works, not as an estimate of the gain on real data.

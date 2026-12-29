# Can you tell when a text-to-SQL agent is wrong?

A text-to-SQL agent rarely says "I can't answer that". Ask how many gold cards are still valid, and it counts every gold card ever issued, because the database has no expiry dates.

This project tests two fixes on a bank database: one page that explains the tables and codes, and one paragraph that lets the agent refuse. The page raised correct answers from 90 to 109 out of 110. On a second set of questions, half of them impossible to answer, the paragraph cut wrong answers from 49% to 21% of the answers given.

## Letting the agent refuse

The agent already had the explanatory page. It got 40 new questions, three times each. Twenty had an answer. The other 20 did not, because the data was missing, a term had no definition, or two teams defined the term differently.

| Setup | Wrong, of answers given | Answerable runs answered | Unanswerable runs refused |
|---|---|---|---|
| Page only | 57/112 (51%) | 60/60 | 8/60 |
| Page and automatic SQL checks | 55/112 (49%) | 60/60 | 8/60 |
| Page, checks and permission to refuse | 15/71 (21%) | 59/60 | 48/60 |

The automatic checks look for mistakes such as sorting numbers stored as text. They added almost nothing, because the page already warns about those.

Refusal did not catch everything. On the gold card question, the agent gave the wrong count in all three runs even when it was allowed to refuse.

The wrong shares are not everyday error rates, since half the questions were unanswerable on purpose. The refusal paragraph also names the same kinds of gap that the test contains, so other kinds may slip through more often. One question was marked wrong in all nine runs because the agent returned codes instead of the words monthly and weekly. Accepting it changes the shares to 48%, 46% and 17%.

The pass marks and scoring rules were set before the runs. They are in [`blind/PLAN.md`](blind/PLAN.md), along with a related test that missed its mark: an agent writing the explanatory page by itself.

## Explaining the tables and codes

The first test used 11 business questions, five times each, on the original database and on a copy with disguised names. The columns have names like `A16`, and nothing explains the status codes.

With only the table definitions, the agent got 20 of 110 runs wrong. In 16 of those, the query ran and returned an answer with no warning in the result. In the other four, it said the database had no crime data, which was also wrong.

Seven of the 16 came from one column. Population is stored as text, so sorting it puts a town of 95,616 people above one of 149,893. Nothing in the output shows the mistake.

With [one page](ONTOLOGY.md) explaining what the tables and codes mean, the agent got 109 of 110 right, and its one miss was a visible SQL error.

| Correct answers (11 questions, 5 runs each) | Table definitions only | With the one-page ontology |
|---|---|---|
| Original database | 48/55 (87%) | 55/55 (100%) |
| Disguised copy | 42/55 (76%) | 54/55 (98%) |

## Why there is a disguised copy

The data is a Czech bank dataset published for a 1999 data mining challenge, whose organisers describe it as real-world data. It has been public for so long that the model seems to know it. In the first trial, the agent used `A16` for 1996 crime figures straight away, although nothing it was given explains that column.

So `disguise.py` builds a second copy with the same rows and new names. `trans` becomes `ledger`, `A16` becomes `X10`, and the Czech codes become Polish-style ones. The build is checked by mapping every row back to the original and by confirming that all 11 answers still match.

The gap between the two setups grew from 13 points on the original to 22 on the copy. A test on the public version alone would have made the ontology look less useful.

## What went wrong without the page

On the original database, all 7 misses had the same cause. Population is stored as text, and the agent sorted or compared it without converting it. Kolin, with 95,616 people, then ranks above Kladno, with 149,893.

On the disguised copy, 13 runs missed:

- In 4 of 5 runs on question 7, the agent said the database had no crime data.
- In 4 of 5 runs on question 8, it counted only the loans in good standing and missed the active loans in debt.
- Twice on question 1, it swapped the 1995 and 1996 unemployment columns.
- The other 3 misses were a date filter the question ruled out (twice) and a wrong guess at the household payment code.

The one miss with the ontology was a SQL error in the final query.

The ontology also made runs cheaper. Median tokens per run fell by 18% on the original and 27% on the copy, even though the prompt was longer.

## Results by question

Correct runs out of 5.

| Question | Original, definitions only | Original, ontology | Disguised, definitions only | Disguised, ontology |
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

## Limits of the first test

- Three questions (1, 2 and 8) were reworded after the first full run, because the wording allowed more than one reasonable answer. They were rerun in all four setups. On the first wording, the scores were 40, 54, 42 and 49 out of 55, in the order of the first table read row by row. The old text is in `QUESTIONS_v1.md`.
- The ontology was written after the questions had been read. It covers every table and code, but this was not a blind test.
- The disguised names may be harder to read as well as unfamiliar, so the larger gap does not prove that the model memorised the original.
- This is a case study: one database with 8 tables, 51 questions across the two tests and one small model (Claude Haiku 5.5).

## A smaller test you can run without a download

[`synthetic/`](synthetic/) holds a second test on an invented repair company with three tables. The agent got 4 of 10 questions right without a data dictionary and 10 of 10 with one. Its codes are random letters, so the model has little to go on without the dictionary. Read it as a check that the method works, not as an estimate of the gain on real data.

## How it works

The agent runs through the Claude Code CLI with no tools, no project files and no saved instructions. It sends one read-only SQL query at a time, for up to 8 queries, and then a final query. `run.py` compares the result of that final query with the stored answer and ignores row order and extra columns.

The published results took 280 runs and 2.2 million tokens, about two thirds of them cached. It ran on a Claude subscription.

## Run it

You need Python 3 and a signed-in Claude Code CLI.

1. Download [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev) and copy `dev_databases/financial/financial.sqlite` to `data/bird/`.
2. Build and check the disguised copy: `python3 disguise.py && python3 disguise.py --check`
3. Run the tests, which make no model calls: `python3 test_run.py`
4. Run a small trial: `python3 run.py --questions 7,11 --repeats 1 --out runs/my-trial`
5. Add `--dataset disguised` to use the copy.
6. Run the refusal test, which makes 360 agent runs: `python3 blind/refusal.py run --out runs/my-refusal`. To see the published numbers without any model calls, run `python3 blind/refusal.py report --out blind/runs/refusal`.

## Licence

The code and `synthetic/` are under the [MIT licence](LICENSE). The questions, answers, ontology pages and run results are adapted from BIRD and use [CC BY-SA 4.0](LICENSE-DATA.md). Agent transcripts are left out because the original bank data has no clear licence.

## Credits

The database and questions 1 to 10 come from [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev), licensed CC BY-SA 4.0, with the changes listed in `QUESTIONS.md`. The bank data was prepared by Petr Berka and Marta Sochorova for the [PKDD'99 Discovery Challenge](https://web.archive.org/web/2016/http://lisp.vse.cz/pkdd99/chall.htm). Coding agents wrote the code. GPT-6.2 Sol wrote the 40 refusal questions, and every reference answer was checked against the database.

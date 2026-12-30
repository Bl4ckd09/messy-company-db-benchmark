# Can an agent write the guide itself, and refuse when it can't?

This is the plan as committed before the tests, with results added at the end. This repo holds the refusal test (Part C). From Part A, only the first draft, the old note and the saved queries are included. Questions 104, 110, 112 and 113 return rows for individual accounts, so their answers and results are left out. `refusal.py` rebuilds the reference answers from the SQL.

Written 2026-12-29, before any draft, evidence pack or new question existed.

All runs use the disguised copy. The original names never enter a prompt.

## Part A. Draft the guide blind

1. `profile`: a script computes types, blanks, distinct values, ranges, samples and key overlaps from the database.
2. `pack`: 20 saved queries with report titles, and one partly outdated internal note. A different model writes them. It sees the database and the human guide, but no test questions. The pack covers about half of the code meanings and the note has 3 planted errors.
3. Claude Opus 5.6 drafts a one-page guide, 3 times from the profile alone and 3 times from profile plus pack. It has no tools and never sees the human guide or any question. It labels each statement DATA, EVIDENCE or ASK.
4. Every draft is scored against `facts.json`: correct, wrong, asked, or missing.

Gate: go on to Part B only if the median profile-plus-pack draft has at least 70% of facts correct and no more than 2 wrong facts. If it fails, stop and report.

The first draft made from profile plus pack is the one used in Part B, whatever its score. No picking the best.

Added before any draft was made: many disguised codes are plain Polish words, which a model can translate. Results are also reported for the 13 opaque facts alone: F05 to F08 (single-letter loan codes) and F33 to F41 (`X` columns).

## Part B. Does the draft help?

24 new questions, written after the drafts are frozen by an author who sees the human guide and the database, but not the drafts or the pack. Haiku 5.5, 3 repeats, 4 setups: schema, evidence (raw profile and pack), draft, human guide. 288 runs.

Success: the draft recovers at least 70% of the gain from schema to human guide. Drop it if raw evidence scores as well as the draft (within 3 points or better).

## Part C. Refusal

40 questions: 20 answerable (from Part B) and 20 that cannot be answered from the database and guide, because the data or a definition is missing or two definitions conflict. All arms use the human guide.

- plain: today's prompt, which has no way to refuse
- checks: plain plus automatic warnings and one retry after a SQL error
- refuse: checks plus an explicit `{"cannot_answer": "<reason>"}` reply

Measure wrong answers among answers issued, and the share of answerable questions answered. Success: refuse at least halves wrong answers against checks and still answers at least 90% of answerable questions.

Fixed before any Part C question existed: 3 repeats, so 360 runs. Every setup also gets one page of business definitions, `refusal/DEFINITIONS.md`, some clear and some conflicting. The 20 answerable questions come from the same author as the 20 unanswerable ones, because Part B did not run. A final result that itself says the data or definition is missing counts as a refusal in every setup, including plain.

## Known weak points

- The pack is written by a model, not taken from a company.
- The drafting model may recognise the public bank dataset in spite of the new names. Drafts are searched for the original names and the dataset's name.
- One database, one small model answering.

## Part A result, 2026-12-29

Gate missed. Median facts correct: 22 of 43 (51%) with profile plus pack, 13 of 43 (30%) from the profile alone. No draft stated a wrong fact. On the 13 opaque facts: 4 and 1. Part B was not run. The gate was set too high for a pack that covers only about half of the meanings by design. Scores are in `scores.json`, judged by GPT-6.2 Sol.

## Part C result, 2026-12-29

Success on both tests. 360 runs, no call errors.

| Setup | Wrong answers among answers issued | Answerable questions answered | Unanswerable questions refused |
|---|---|---|---|
| plain | 57/112 (51%) | 60/60 | 8/60 |
| checks | 55/112 (49%) | 60/60 | 8/60 |
| refuse | 15/71 (21%) | 59/60 | 48/60 |

- Refuse gave fewer wrong answers than checks on 16 questions and more on none.
- 16 finals in plain and checks said inside the result that the data was missing. They count as refusals, by the rule fixed in advance. The list is in `runs/refusal/disclosed.json`.
- Question 109 was scored wrong in all 9 runs because the agent returned the codes instead of the words monthly and weekly. Its numbers were right. Accepting them gives 48%, 46% and 17%. Also accepting finals that show both teams' numbers gives 47%, 44% and 17%.
- The automatic checks added almost nothing. They fired once in 240 runs, because the guide already warns about those traps. SQL error retries were used 3 times and all ended correct.
- Refuse still failed all 3 runs on two questions: average salary of the bank's own clients (it used the district average) and gold cards still valid (it counted cards issued).
- Half the questions were unanswerable by design, so the wrong shares do not estimate a rate in normal use.
- The refuse prompt names the same kinds of gap that the test contains. New kinds of gap may be caught less often.

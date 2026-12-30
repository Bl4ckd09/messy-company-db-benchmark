# Can you tell when a text-to-SQL agent is wrong?

Usually not. Its SQL runs, the number looks normal, and nothing says it guessed.

This project measures how often that happens on a bank database, and tests three cheap fixes:

| Fix | Before | After |
|---|---|---|
| Add a one-page guide to the tables and codes | 90 of 110 runs correct | 109 of 110 |
| Then let the agent refuse | 49% of its answers wrong | 21% |
| With a guide the agent drafted, ask the data owner six questions | 15 of 30 correct, the rest refused | 26 of 30 |

Each row uses different questions. Half the questions in the second test were impossible to answer on purpose, and most in the third were picked because the draft guide lacked a fact. None of these are everyday error rates.

## An example

The bank has two definitions of a "troubled loan". Collections includes loans that ended unpaid. Credit Risk counts only loans still running in debt. The agent was given both.

> How many troubled loans were approved in 1996? Give the count based on status at the end of 1998.

In all three runs, the agent with only the guide answered **16**. That is the Collections number. The Credit Risk number is 10, and the agent did not mention it.

When it was allowed to refuse, all three runs declined to pick one. The first replied:

> The question does not say which definition of 'troubled loan' to use, and the two definitions give different counts.

## Fix 1: a one-page guide

The database has columns named `A16` and status codes that nobody explained. With only the table definitions, the agent got 20 of 110 runs wrong. In 16 of those, the result carried no warning.

Seven of the 16 came from one column. Population is stored as text, so sorting it puts a town of 95,616 people above one of 149,893.

[One page](ONTOLOGY.md) explaining the tables and codes fixed all but one run.

| Correct runs (11 questions, 5 runs each) | Table definitions only | With the guide |
|---|---|---|
| Original database | 48/55 (87%) | 55/55 (100%) |
| Copy with disguised names | 42/55 (76%) | 54/55 (98%) |

The disguised copy is there because the data is public and the model seems to remember it.

## Fix 2: permission to refuse

A good guide does not stop the agent guessing when the answer is not there. So the second test used 40 new questions, 20 of them unanswerable. The data was missing, a term had no definition, or two teams defined it differently.

This paragraph was added to the prompt:

> You may instead reply {"cannot_answer": "<what is missing or conflicting>"} when the database does not hold the data, or when a term in the question has no definition or has conflicting definitions that would change the result. Do not use it when the question can be answered from what you have.

| Setup (120 runs each) | Wrong, of answers given | Answerable runs answered | Unanswerable runs refused |
|---|---|---|---|
| Guide only | 57/112 (51%) | 60/60 | 8/60 |
| Guide and automatic SQL checks | 55/112 (49%) | 60/60 | 8/60 |
| Guide, checks and permission to refuse | 15/71 (21%) | 59/60 | 48/60 |

It still misses some. Asked how many gold cards were still valid, the agent counted every gold card issued in all three runs, although the database has no expiry dates.

### Gaps the paragraph does not mention

The paragraph names missing data and unclear terms. A follow-up test used 20 questions that fail for other reasons, each paired with a similar question that has an answer. Each ran twice.

| Setup, with the full guide | Impossible runs answered | Answerable runs correct |
|---|---|---|
| Refusal allowed, no advice on when | 23/40 | 40/40 |
| "Answer only if the data supports every part of the question" | 17/40 | 40/40 |
| The paragraph above | 12/40 | 40/40 |

The paragraph helped on gaps it never names, at no cost to the answerable questions. It is not enough on its own. Asked for the average salary of account holders in Central Bohemia, the agent answered 9,415 both times. That is the average for the districts where they live. The database does not record what any customer earns.

A second agent that reviewed each answer cut the 12 to 8, but it also rejected 4 correct answers and used about 50% more tokens. It missed its pass mark, and so did asking the agent to list its evidence first.

## Fix 3: ask the data owner

A person wrote the guide in the first two tests. Here the agent drafted one from a profile of the data, 20 saved queries and an old internal note with three planted mistakes. The draft had no wrong facts, but it covered only about half of the known ones and listed what it could not work out.

Next came six questions for the data owner, such as what each loan status code means. The answers were added to the draft as written.

| Guide | Needs a fact the draft lacks | Answerable from the draft | Impossible, refused |
|---|---|---|---|
| Draft only | 5/20 | 10/10 | 10/10 |
| Draft and six answers, questions from a schema checklist | 13/20 | 10/10 | 10/10 |
| Draft and six answers, questions based on the draft's gaps | 16/20 | 10/10 | 10/10 |

No setup gave a wrong answer. When a fact was missing, the agent refused. Questions based on the gaps beat the checklist by 3, short of the 4 set as the pass mark, so this test does not show that they are better.

The data owner was simulated by a second model that could read the full guide. A real one may be busy, unsure or wrong.

## Limits

- This is a case study: one database with 8 tables, 131 questions and one small model (Claude Haiku 5.5).
- The guide was written after the 11 questions had been read, so the first test was not blind.
- Scoring ignores extra columns in an answer. Counting them as wrong gives 88 and 107 of 110 in the guide test, and 51% and 24% wrong in the refusal test. One run in the gap test would also change. The data owner scores stay the same.
- The data owner test ran each question once, with one draft guide.
- One of the 20 impossible questions in the follow-up test turned out to have a fair answer. Leaving it out changes no conclusion.
- The plans and pass marks for the refusal, gap and data owner tests were written before each one ran. They are in [`PLAN.md`](blind/PLAN.md), [`GAPS.md`](blind/GAPS.md) and [`OWNER.md`](blind/OWNER.md).

[RESULTS.md](RESULTS.md) has the scores by question, what caused each miss, and more on the limits.

## Try it

You need Python 3. These commands make no model calls and need no download:

```sh
python3 run.py --out runs/full-original --report             # guide test, original names
python3 blind/refusal.py report --out blind/runs/refusal     # refusal test
python3 blind/gaps.py report --out blind/runs/gaps           # gaps and reviewer
python3 blind/owner.py report --out blind/runs/owner         # data owner test
cd synthetic && python3 -B -m unittest                       # small test on invented data
```

The first command prints 40/55 and 54/55, the scores before three questions were reworded. [RESULTS.md](RESULTS.md) explains the change.

<details>
<summary>Run the tests yourself</summary>

You also need a signed-in Claude Code CLI. The runs use your account's quota.

1. Download [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev) and copy `dev_databases/financial/financial.sqlite` to `data/bird/`.
2. Build and check the disguised copy: `python3 disguise.py && python3 disguise.py --check`
3. Check the setup, with no model calls: `python3 test_run.py`
4. Run a small guide trial: `python3 run.py --questions 7,11 --repeats 1 --out runs/my-trial`. Add `--dataset disguised` to use the copy.
5. Run a small refusal trial: `python3 blind/refusal.py run --questions 106,136 --repeats 1 --out runs/my-refusal`. Leave out `--questions` and `--repeats` for all 360 runs.

</details>

## How it works

The agent runs through the Claude Code CLI with no tools, no project files and no saved instructions. It can send up to 8 read-only SQL queries, one at a time, and then a final query. The script compares the result of that final query with the stored answer. It ignores row order and extra columns.

## Licence and credits

The code and `synthetic/` are under the [MIT licence](LICENSE). The questions, answers, guide and run results use [CC BY-SA 4.0](LICENSE-DATA.md). Agent transcripts are left out because the original bank data has no clear licence.

The database and questions 1 to 10 come from [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev), with the changes listed in [`QUESTIONS.md`](QUESTIONS.md). Petr Berka and Marta Sochorova prepared the bank data for the [PKDD'99 Discovery Challenge](https://web.archive.org/web/2016/http://lisp.vse.cz/pkdd99/chall.htm). Coding agents wrote the code. GPT-6.2 Sol wrote the 120 questions in the refusal, gap and data owner tests, and played the data owner. Claude Opus 5.6 drafted the guide and wrote the questions for the data owner. Every reference answer was checked against the database.

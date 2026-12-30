# Can the agent learn from the data owner?

> This is the plan as committed before the test, with results added at the end. The name of the project owner is replaced by "the project owner". Of the evidence behind the draft guide, the old note and the saved queries are here. The database profile is left out because it lists sample account numbers.

Written 2026-12-30, before any owner question, owner answer or exam question existed. Disguised copy only.

1. **Start:** the frozen agent-written guide `drafts/pack-1.md`.
2. **Exam:** 40 new questions, frozen before the owner is asked anything. 20 are recoverable: they need at least one fact the draft lacks. 10 are already answerable from the draft. 10 are blocked, because the data does not exist. The author sees the human guide and which facts the draft lacks, but no owner questions.
3. **Owner questions:** two sets of 6, both by Claude Opus 5.6. The checklist set comes from the schema alone. The agent set comes from the schema, profile and draft, so it can target what is unsettled. Each question may cover one column or one column's codes. Neither author sees the exam.
4. **Owner:** the project owner answers all 12 in one shuffled list, without being told which set each belongs to, using `ONTOLOGY_DISGUISED.md` as the fact sheet. "Not known" is allowed. The answers are used word for word.
5. **Run:** Haiku 5.5, 3 guides (draft, draft plus checklist answers, draft plus agent answers), 1 run per question, 120 runs. All use the refuse setup from `refusal.py`.

Measure: recoverable questions right, already answerable questions right, blocked questions answered.

Success: the agent set gets at least 4 more of the 20 recoverable questions right than the checklist set, at least 9 of 10 already answerable ones right, and answers no more blocked questions than the draft alone. If the checklist ties or wins, the advice is to use a checklist.

Weak points: the project owner has seen the project, one run per question is noisy, and the exam author knew which facts were missing.

## Note before any owner answer or run

Comparing the two question sets with the frozen exam shows that the main success test is close to unreachable. Both sets ask about loan status, payment purpose and statement cycle. Only the agent set covers `X10` and `X12`, which can help on 3 exam questions (217, 219, 220), and the bar is 4. The bar stays as written. The more useful number is how much six owner answers add to the draft alone, and it will be reported as a secondary result.

## Change before any owner answer or run, 2026-12-30

The project owner asked for a simulated data owner instead of answering in person. GPT-6.2 Sol answers the 12 shuffled questions from `ONTOLOGY_DISGUISED.md`, without the set labels or the exam. This is a best case, because a real owner may be brief, unsure or wrong.

## Result, 2026-12-30

| Guide | Recoverable right (20) | Ready right (10) | Blocked refused (10) | Wrong answers |
|---|---|---|---|---|
| draft | 5 | 10 | 10 | 0 |
| draft plus checklist answers | 13 | 10 | 10 | 0 |
| draft plus agent answers | 16 | 10 | 10 | 0 |

The success test was missed: the agent set beat the checklist by 3, and the bar was 4. Secondary result: six simulated owner answers raised answerable questions right from 15 to 26 of 30, with no wrong answer in any setup. The 4 questions still refused need the municipality and city columns, which neither set asked about.

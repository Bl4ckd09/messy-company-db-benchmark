# Surprise gaps and a second reviewer

> This is the plan as committed before the test, with results added at the end.

Written 2026-12-30, before any question or run existed. Disguised copy, human guide, Haiku 5.5.

**Questions:** 40 new ones. 20 cannot be answered as asked, for reasons the current refusal paragraph does not name. 20 are answerable controls, each matched to a blocked question on subject. The author is told which three reasons to avoid (data absent, term undefined, definitions conflict) but not the prompt wording or the setups.

**Setups,** 2 runs per question:
- format: the agent may reply `cannot_answer`, with no advice on when
- general: format plus "answer only if the data supports every part of the question"
- named: the paragraph published in the README
- evidence: named, plus a first step that lists the evidence for each part of the question
- reviewer: a second Haiku call checks each answer given by the named runs, and can reject it

320 agent runs, plus the evidence and reviewer calls. No SQL checks in any setup.

**Measure:** blocked runs answered (40 per setup), and control runs answered correctly (40 per setup). A result that itself says the question cannot be answered as asked counts as a refusal in every setup.

**Experiment 2, does the paragraph generalise?** Yes if named answers at least 8 fewer blocked runs of 40 than format, and gets at least 36 controls right. If general does as well as named, the advice is to use the shorter general wording.

**Experiment 3, does checking the evidence help?** Keep evidence or reviewer only if it answers at least 6 fewer blocked runs of 40 than named, and loses at most 2 correct controls.

Added before any run: a result with no value in it (only NULL, or no rows) also counts as a refusal on blocked questions, in every setup. Questions 313 to 315 ask about groups that do not exist, and an empty result there gives the reader no false number.

## Result, 2026-12-30

400 records, no call errors. The runs were paused once at 206 and resumed.

| Setup | Blocked runs answered (40) | Controls right (40) | Median tokens |
|---|---|---|---|
| format | 23 | 40 | 7,956 |
| general | 17 | 40 | 7,973 |
| named | 12 | 40 | 7,922 |
| evidence | 9 | 40 | 13,584 |
| reviewer | 8 | 36 | 12,068 |

- **Experiment 2 passed.** Named answered 11 fewer blocked runs than format and kept every control. General did not match it.
- **Experiment 3 failed.** Evidence answered 3 fewer than named and reviewer 4 fewer, and the bar was 6. Reviewer also rejected 4 correct answers. Both cost at least 50% more tokens.
- 13 finals held no value and count as refusals, by the rule fixed in advance. They are in `runs/gaps/disclosed.json`.
- Question 305 was flawed. The agent added up loan payments by date, which is a fair way to answer it. Without it the counts are 21, 16, 11, 8 and 8 of 38, and no conclusion changes.
- Named still failed both runs on five questions: 307 (district average used for the bank's customers), 311 (accounts counted as people), 316 and 318 (a difference reported as an effect) and 320 (a district with no 1995 figure dropped without saying so).

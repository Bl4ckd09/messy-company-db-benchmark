# Does a data dictionary improve text-to-SQL?

A fictional repair company stores work and charges in SQLite. The schema says where to join the tables, but fields such as `phase` and `code` contain values without obvious meanings. This demo tests whether a short [data dictionary](DICTIONARY.md) helps a model write the right SQL.

## Experiment

Both conditions get the same schema, four sample rows per table, and the same ten questions. One condition also gets the dictionary. The questions cover basic joins and counts as well as work status, charge codes, and quantities stored as text. Each question gets a fresh model call in each condition. The model returns one query and cannot inspect the database further.

A query counts as correct only if its result matches the reference on two independently seeded in-memory databases. The second database does not appear in the prompt. Scoring ignores row order and keeps duplicate rows. Invalid and disallowed queries count as misses. The harness limits execution to read-only queries against the synthetic tables.

This is a small paired comparison, with one response per condition per question. The dictionary explains how to interpret codes that the schema alone does not define. The score measures the value of that extra information in this setup. It does not estimate the effect on production databases or on agents that can explore a database before answering.

All fixtures are generated locally. This repository includes no bank data, private questions, or session transcripts. The checked-in result file records outcomes, not prompts or SQL replies.

## Results

Claude Haiku 5.5 answered 4 of 10 questions with the schema and sample rows, and 10 of 10 with the same inputs plus the dictionary.

| Condition | Correct | Valid SQL with the wrong result | Invalid or disallowed SQL |
|---|---:|---:|---:|
| Schema and sample rows | 4 | 6 | 0 |
| Schema, sample rows, and dictionary | 10 | 0 | 0 |

Both conditions got the four questions that only needed the table structure and readable values. Without the dictionary, the model missed all six questions that depended on opaque work or charge codes. All six passed with the dictionary. See [per-question scores](results.json).

## Run locally

The tests use only Python 3.10 or newer and make no model calls.

```sh
python3 -B -m unittest -v
```

To repeat the comparison, use a signed-in [Claude Code CLI](https://code.claude.com/docs). The command calls the model 20 times and uses your account quota. It sends only the synthetic prompts.

```sh
python3 -B benchmark.py --model claude-haiku-5-5 --workers 4 > new-results.json
```

[MIT license](LICENSE)

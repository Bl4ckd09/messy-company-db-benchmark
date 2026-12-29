# Does a data dictionary improve text-to-SQL?

A fictional repair company stores work and charges in SQLite. The schema says where to join the tables, but fields such as `phase` and `code` contain values without obvious meanings. This demo tests whether a short [data dictionary](DICTIONARY.md) helps a model write the right SQL.

## Experiment

Both conditions get the same schema, four sample rows per table, and the same ten questions. One condition also gets the dictionary. The questions cover basic joins and counts as well as work status, charge codes, and quantities stored as text.

In the one-shot run, the model returns one final query. In the exploration run, each condition can first try up to three read-only queries against the database that supplied the sample rows. Each attempt uses one slot, even if the query is rejected. The model sees up to 12 rows per attempt and can submit its final query early.

A query counts as correct only if its result matches the reference on two independently seeded in-memory databases. The second database does not appear in the prompt. Scoring ignores row order and keeps duplicate rows. Invalid and disallowed queries count as misses. The harness limits execution to read-only queries against the synthetic tables.

Each comparison has ten paired questions and one trial per condition per question. The dictionary explains what the opaque codes mean. The results don't estimate the effect on production databases, other models, or agents with a larger search budget.

All fixtures are generated locally. This folder includes no bank data, private questions, or session transcripts. The result files record outcomes and query counts, not prompts, SQL replies, or query output.

## Results

Claude Haiku 5.5 got the same questions right in both runs.

| Query mode | Input | Correct | Exploratory queries |
|---|---|---:|---:|
| One shot | Schema and sample rows | 4/10 | 0 |
| One shot | Schema, sample rows, and dictionary | 10/10 | 0 |
| Up to three probes | Schema and sample rows | 4/10 | 11 |
| Up to three probes | Schema, sample rows, and dictionary | 10/10 | 0 |

The four questions that did not require code meanings passed in every condition. In the exploration run without the dictionary, the model used probes on all six code-dependent questions and still returned the wrong result on each. The dictionary condition answered all six without probing. See the [one-shot results](results.json) and [exploration results](exploration-results.json).

## Run locally

The tests use only Python 3.10 or newer and make no model calls.

```sh
cd synthetic
python3 -B -m unittest -v
```

To repeat either comparison, use a signed-in [Claude Code CLI](https://code.claude.com/docs). The one-shot command makes 20 model calls. The exploration command can make up to 80. Both use your account quota and send only synthetic material.

```sh
python3 -B benchmark.py --model claude-haiku-5-5 --workers 4 > new-results.json
python3 -B benchmark.py --model claude-haiku-5-5 --workers 4 --explore > new-exploration-results.json
```

[MIT license](../LICENSE)

from collections import Counter
from contextlib import closing
import json
import unittest

from benchmark import CASES, PROBE_BUDGET, PROBE_ROWS, SEEDS, database, explore, prompt, rows, score


class BenchmarkTest(unittest.TestCase):
    def test_reference_queries_have_answers(self):
        for seed in SEEDS:
            with closing(database(seed)) as db:
                for name, _, query in CASES:
                    with self.subTest(seed=seed, question=name):
                        actual = rows(db, query)
                        self.assertTrue(actual)
                        self.assertNotIn((None,), actual)
                self.assertEqual(rows(db, 'SELECT count(*) FROM work'), Counter({(100,): 1}))
                self.assertEqual(rows(db, 'SELECT count(*) FROM charge'), Counter({(240,): 1}))

    def test_comparison_checks_both_seeds_and_row_multiplicity(self):
        reference = next(sql for name, _, sql in CASES if name == 'billable')
        with closing(database(SEEDS[0])) as db:
            constant = next(iter(rows(db, reference)))[0]
        self.assertEqual(score(f'SELECT {constant}', reference), 'wrong_result')
        self.assertEqual(score('SELECT label FROM hub ORDER BY label DESC', 'SELECT label FROM hub'), 'correct')
        self.assertEqual(score('SELECT label FROM hub UNION ALL SELECT label FROM hub', 'SELECT label FROM hub'),
                         'wrong_result')

    def test_invalid_or_disallowed_sql_is_not_scored_as_an_answer(self):
        reference = 'SELECT count(*) FROM hub'
        for sql in ('DELETE FROM hub', 'PRAGMA table_info(hub)', 'SELECT * FROM missing',
                    'SELECT count(*) FROM hub; SELECT 1', 'SELECT 1 FROM charge a, charge b'):
            with self.subTest(sql=sql):
                self.assertEqual(score(sql, reference), 'invalid_sql')

    def test_only_the_guide_changes_between_conditions(self):
        question = 'How many work orders are active?'
        guide = 'Synthetic guide fixture'
        self.assertEqual(prompt(question, guide).replace(f'Data dictionary:\n{guide}\n\n', ''), prompt(question, ''))

    def test_exploration_returns_bounded_rows_and_counts_rejected_attempts(self):
        replies = iter((
            {"probe": "SELECT wid FROM work ORDER BY wid"},
            {"probe": "DELETE FROM work"},
            {"probe": "SELECT count(*) FROM work"},
            {"final": "SELECT count(*) FROM work"},
        ))
        requests = []

        def ask(request):
            requests.append(request)
            return json.dumps(next(replies)), ["test-model"]

        sql, models, used = explore(ask, "How many work orders?")
        self.assertEqual((sql, models, used), ("SELECT count(*) FROM work", ["test-model"], PROBE_BUDGET))
        self.assertEqual(len(requests), PROBE_BUDGET + 1)
        self.assertIn("Probes remaining: 0. Return a final query now.", requests[-1])
        history = json.loads(requests[-1].split("Previous probes and results:\n")[1].split("\n\nProbes remaining:")[0])
        self.assertEqual(history[0]["result"], {"columns": ["wid"], "rows": [[i] for i in range(1, PROBE_ROWS + 1)],
                                                "truncated": True})
        self.assertIn("error", history[1]["result"])
        self.assertEqual(history[2]["result"]["rows"], [[100]])

    def test_exploration_requires_final_answer_and_can_skip_probes(self):
        self.assertEqual(explore(lambda _: ('{\"probe\": \"SELECT 1\"}', []), ""),
                         (None, [], PROBE_BUDGET))
        self.assertEqual(explore(lambda _: ('{\"final\": \"SELECT 1\"}', []), ""),
                         ("SELECT 1", [], 0))
        self.assertEqual(explore(lambda _: ('{\"final\": \"SELECT 1\", \"probe\": \"SELECT 2\"}', []), ""),
                         (None, [], 0))


if __name__ == '__main__':
    unittest.main()

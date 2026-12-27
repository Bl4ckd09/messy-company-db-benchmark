from collections import Counter
from contextlib import closing
import unittest

from benchmark import CASES, SEEDS, database, prompt, rows, score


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


if __name__ == '__main__':
    unittest.main()

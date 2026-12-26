import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import scoring  # noqa: E402


class Scoring(unittest.TestCase):
    def test_recovers_known_values_without_noise(self):
        quality = {f"T{i}": 50 + 3 * i for i in range(8)}
        lenient = {"harsh": -10, "fair": 0, "kind": 10}
        plan = scoring.assign(list(quality), list(lenient), 2)
        rows = [(t, j, quality[t] + lenient[j]) for t, panel in plan.items() for j in panel]
        self.assertNotEqual(scoring.ranking(scoring.averages(rows)), scoring.ranking(quality))
        got, bias = scoring.fit(rows, shrink=0)
        self.assertEqual(scoring.ranking(got), scoring.ranking(quality))
        self.assertAlmostEqual(bias["kind"] - bias["harsh"], 20, places=4)
        self.assertAlmostEqual(got["T7"] - got["T0"], 21, places=4)

    def test_teams_without_a_shared_judge_are_reported(self):
        rows = [("A", "x", 80), ("B", "x", 70), ("C", "y", 50), ("D", "y", 40)]
        self.assertCountEqual(scoring.groups(rows), [{"A", "B"}, {"C", "D"}])
        self.assertEqual(len(scoring.groups(rows + [("A", "y", 60)])), 1)

    def test_assignment_is_even_and_connected(self):
        for teams, judges, per in ((24, 6, 3), (7, 4, 2), (10, 5, 2)):
            names = [f"J{i}" for i in range(judges)]
            plan = scoring.assign(list(range(teams)), names, per)
            load = [sum(j in p for p in plan.values()) for j in names]
            self.assertLessEqual(max(load) - min(load), 1)
            self.assertTrue(all(len(set(p)) == per for p in plan.values()))
            self.assertEqual(len(scoring.groups([(t, j, 0) for t, p in plan.items() for j in p])), 1)
        with self.assertRaises(ValueError):
            scoring.assign([1], ["a"], 2)

    def test_winner_that_hangs_on_one_judge(self):
        rows = [("A", "x", 90), ("A", "y", 60), ("A", "z", 60), ("B", "x", 60), ("B", "y", 65), ("B", "z", 65)]
        self.assertEqual(scoring.fragile_winner(rows), {"x": "B"})

    def test_result_does_not_depend_on_row_order(self):
        rng = random.Random(0)
        rows = [(t, j, rng.randint(40, 90)) for t in range(9) for j in rng.sample("abcde", 3)]
        first = scoring.fit(rows)[0]
        rng.shuffle(rows)
        for team, value in scoring.fit(rows)[0].items():
            self.assertAlmostEqual(first[team], value, places=5)


if __name__ == "__main__":
    unittest.main()

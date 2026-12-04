"""Checks the agreement statistics against hand-computed values (synthetic fixtures only)."""
import unittest
from collections import Counter

from score_annotations import cohen_kappa, consensus, fleiss_kappa


class Stats(unittest.TestCase):
    def test_cohen_known_value(self):
        # 50 items: both ACT 20, both ASK 15, rater1 ACT/rater2 ASK 5, rater1 ASK/rater2 ACT 10.
        a = ["ACT"] * 20 + ["ASK"] * 15 + ["ACT"] * 5 + ["ASK"] * 10
        b = ["ACT"] * 20 + ["ASK"] * 15 + ["ASK"] * 5 + ["ACT"] * 10
        # po = 0.70, pe = 0.5*0.6 + 0.5*0.4 = 0.50, kappa = 0.40
        self.assertAlmostEqual(cohen_kappa(a, b), 0.4, places=9)

    def test_cohen_perfect_and_chance(self):
        x = ["ACT", "ASK", "STOP", "ASK"]
        self.assertEqual(cohen_kappa(x, x), 1.0)
        self.assertAlmostEqual(cohen_kappa(["ACT", "ACT", "ASK", "ASK"], ["ACT", "ASK", "ACT", "ASK"]), 0.0, places=9)

    def test_fleiss(self):
        same = [Counter({"ACT": 3}), Counter({"ASK": 3}), Counter({"STOP": 3})]
        self.assertAlmostEqual(fleiss_kappa(same), 1.0, places=9)
        # 2 items, 3 raters: item1 ACT,ACT,ASK ; item2 ASK,ASK,ACT -> pbar = 1/3, pe = 0.5, kappa = -1/3
        mixed = [Counter({"ACT": 2, "ASK": 1}), Counter({"ASK": 2, "ACT": 1})]
        self.assertAlmostEqual(fleiss_kappa(mixed), -1 / 3, places=9)

    def test_consensus_and_ties(self):
        votes = {"a": ["ACT", "ACT", "ASK"], "b": ["ACT", "ASK"], "c": ["STOP", "STOP"]}
        self.assertEqual(consensus(votes, {}), {"a": "ACT", "b": None, "c": "STOP"})
        self.assertEqual(consensus(votes, {"b": "ASK"})["b"], "ASK")


if __name__ == "__main__":
    unittest.main()

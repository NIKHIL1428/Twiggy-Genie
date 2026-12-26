"""Regression for the official-sample evaluation contract."""
import unittest
import json
from backend.catalogue import DATASET
from scripts.evaluate import run

class EvaluationTests(unittest.TestCase):
    def test_all_official_samples_and_safety_checks(self):
        cases=json.loads((DATASET/"intents.json").read_text(encoding="utf-8"))
        report=run(cases)
        self.assertEqual(report["cases"],40)
        self.assertEqual(report["constraint_violations"],0)
        self.assertGreaterEqual(report["successes"],35)
        self.assertEqual(report["provider_cost_usd"],0)
        self.assertEqual({x["id"] for x in report["results"]},set(range(1,41)))
        # Sample 5 requires a high-value order despite a 400 INR budget.
        case5=next(x for x in report["results"] if x["id"]==5)
        self.assertFalse(case5["success"])
        self.assertEqual(case5["orders"],0)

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


    def test_generic_provider_suggestions_still_use_eligible_catalogue(self):
        import tempfile
        from pathlib import Path
        from backend.main import create_app
        from backend.llm_planner import CompatiblePlanner
        from scripts.evaluate import evaluate_case
        cases=json.loads((DATASET/"intents.json").read_text(encoding="utf-8"))
        # Simulate one class of model error (speculative catalogue selectors).
        # This is regression coverage, not a recorded provider response.
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"eval.sqlite3")
            rules=app.state.agent.planner
            proposal={"action":"order","query":"vegetarian dinner","cuisine":"North Indian"}
            app.state.agent.planner=CompatiblePlanner(rules,"https://example.invalid/v1","test-model","fake-local-test-key",
                transport=lambda _ : {"choices":[{"message":{"content":json.dumps(proposal)}}]})
            for case in cases:
                if case["id"] not in (2,14,28,35):
                    continue
                with self.subTest(id=case["id"]):
                    row=evaluate_case(app,case)
                    self.assertTrue(row["success"],row)
                    self.assertEqual(row["violations"],[])
                    self.assertEqual(row["first_mode"],"llm")

    def test_failure_audit_separates_safe_recovery_from_exact_success(self):
        from scripts.audit_eval_failures import audit
        cases = json.loads((DATASET / "intents.json").read_text(encoding="utf-8"))
        report = audit(cases)
        self.assertEqual(report["strict_successes"], 35)
        self.assertEqual(report["strict_constraint_violations"], 0)
        rows = {row["id"]: row for row in report["diagnostic_cases"]}
        self.assertEqual(set(rows), {5, 15, 20, 29, 34})
        self.assertTrue(rows[5]["high_value_conflicts_with_budget"])
        for row in rows.values():
            self.assertEqual(row["eligible_exact"], 0)
            self.assertEqual(row["orders_placed"], 0)
            self.assertEqual(row["provider_attempts"], 0)
        self.assertEqual({i for i, r in rows.items() if r["recovery"] == "explicit_alternative_preview_then_decline"}, {15, 20, 29})

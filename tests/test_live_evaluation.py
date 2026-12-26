import unittest
from scripts.evaluate_live import estimated_cost,summarize,pacing_delay

class LiveEvaluationTests(unittest.TestCase):
    def row(self,**updates):
        return {"id":1,"success":True,"violations":[],"first_mode":"llm","planner_status":"provider_ok",
            "tool_calls":5,"latency_ms":650,"provider_attempts":1,"provider_responses":1,
            "input_tokens":1000,"output_tokens":100,"provider_models":["openai/gpt-oss-20b"],"usage_complete":True}|updates

    def test_cost_from_reported_tokens_not_invented(self):
        self.assertAlmostEqual(estimated_cost(self.row()),0.000206)
        report=summarize([self.row()])
        self.assertEqual(report["first_turn_llm_cases"],1)
        self.assertAlmostEqual(report["estimated_total_provider_cost_usd"],0.000206)
        self.assertTrue(report["usage_complete"])

    def test_fallback_and_incomplete_usage_are_distinguished(self):
        fallback=self.row(id=2,first_mode="deterministic",planner_status="provider_http_429",
            provider_attempts=1,provider_responses=0,input_tokens=0,output_tokens=0,usage_complete=False)
        report=summarize([self.row(),fallback,{"id":3,"success":False,"transport_error":"http_500"}])
        self.assertEqual(report["first_turn_fallback_cases"],1)
        self.assertEqual(report["first_turn_rate_limited_cases"],1)
        self.assertEqual(report["completed_cases"],2)
        self.assertEqual(report["success_rate_pct"],66.67)
        self.assertIsNone(report["estimated_total_provider_cost_usd"])
        self.assertFalse(report["usage_complete"])

    def test_unpriced_model_reports_unknown_cost(self):
        row=self.row(provider_models=["other-model"])
        self.assertIsNone(estimated_cost(row))
        self.assertIsNone(summarize([row])["estimated_total_provider_cost_usd"])


    def test_cooldown_only_after_rate_limit(self):
        self.assertEqual(pacing_delay(self.row(),15,60),15)
        self.assertEqual(pacing_delay(self.row(planner_status="provider_http_429"),15,60),60)
        self.assertEqual(pacing_delay(self.row(planner_status="provider_http_429"),90,60),90)

import json
import unittest
from backend.agent_planner import RulePlanner
from backend.llm_planner import CompatiblePlanner
from backend.models import Profile

class LLMPlannerTests(unittest.TestCase):
    def setUp(self):
        self.profile=Profile(diet="veg",city="Delhi",allergens=["peanut"],budget=500)
        self.rules=RulePlanner(["Masala Dosa","Paneer Biryani"])

    def planner(self,proposal):
        return CompatiblePlanner(self.rules,"https://example.invalid/v1","test-model","fake-local-test-key",
            transport=lambda p:{"choices":[{"message":{"content":json.dumps(proposal)}}]})

    def test_model_cannot_relax_explicit_constraints(self):
        planner=self.planner({"action":"order","query":"chicken","requirements":{"max_total":900,"diet":"nonveg"}})
        plan,mode=planner.plan_with_history("order masala dosa under 300 no peanuts vegetarian",[],self.profile)
        self.assertEqual(mode,"llm")
        self.assertEqual(plan.query,"masala dosa")
        self.assertEqual(plan.requirements.max_total,300)
        self.assertEqual(plan.requirements.diet,"veg")
        self.assertIn("peanuts",plan.requirements.exclude_allergens)

    def test_llm_cannot_emit_place_or_cancel(self):
        for action in ("place_order","cancel","clear"):
            p=self.planner({"action":action})
            plan,mode=p.plan_with_history("something nice",[],self.profile)
            self.assertEqual(plan.action,"clarify")
            self.assertEqual(mode,"deterministic")

    def test_vague_message_cannot_become_cart_mutation(self):
        p=self.planner({"action":"order","query":"masala dosa"})
        self.assertEqual(p.plan_with_history("something nice",[],self.profile)[0].action,"clarify")

    def test_cart_edit_and_edit_question_never_call_provider(self):
        planner=self.planner({"action":"order","query":"masala dosa"})
        planner.transport=lambda _: self.fail("Explicit edit must not call provider")
        for message,action in (("please remove the dosa","remove"),("make dosa two","quantity"),
                               ("swap dosa for paneer","swap"),("remove dosa?","clarify"),("don't remove dosa","clarify")):
            plan,mode,status,usage=planner.plan_with_telemetry(message,[],self.profile)
            self.assertEqual((plan.action,mode,status,usage.attempts),(action,"deterministic","not_needed",0))

    def test_provider_failure_falls_back(self):
        def unavailable(_):
            raise OSError("offline")
        p=CompatiblePlanner(self.rules,"https://example.invalid/v1","test-model","fake-local-test-key",unavailable)
        plan,mode=p.plan_with_history("order masala dosa",[],self.profile)
        self.assertEqual(mode,"deterministic")
        self.assertEqual(plan.action,"order")

    def test_groq_gpt_oss_options_and_no_private_address(self):
        sent=[]
        def transport(payload):
            sent.append(payload)
            return {"choices":[{"message":{"content":json.dumps({"action":"order","min_spice":3})}}]}
        planner=CompatiblePlanner(self.rules,"https://api.groq.com/openai/v1","openai/gpt-oss-20b","fake-local-test-key",transport)
        profile=self.profile.model_copy(update={"address":"private example address"})
        plan,mode=planner.plan_with_history("order something spicy under 300",[],profile)
        self.assertEqual(mode,"llm")
        self.assertEqual(plan.requirements.max_total,300)
        self.assertEqual(sent[0]["response_format"],{"type":"json_object"})
        self.assertEqual(sent[0]["reasoning_effort"],"low")
        self.assertFalse(sent[0]["include_reasoning"])
        self.assertNotIn("max_tokens",sent[0])
        self.assertNotIn("private example address",json.dumps(sent[0]))
        self.assertNotIn("fake-local-test-key",json.dumps(sent[0]))

    def test_provider_400_retries_minimal_and_401_does_not_retry(self):
        from urllib.error import HTTPError
        sent=[]
        def retry(payload):
            sent.append(payload)
            if len(sent)==1:raise HTTPError("https://api.groq.com",400,"redacted",None,None)
            return {"choices":[{"message":{"content":'{"action":"order","min_spice":3}'}}]}
        p=CompatiblePlanner(self.rules,"https://api.groq.com/openai/v1","openai/gpt-oss-20b","fake-local-test-key",retry)
        self.assertEqual(p.plan_with_diagnostics("order something spicy",[],self.profile)[2],"provider_ok")
        self.assertEqual(len(sent),2)
        self.assertNotIn("response_format",sent[1])
        calls=[]
        def bad_key(payload):
            calls.append(payload)
            raise HTTPError("https://api.groq.com",401,"private fake detail",None,None)
        p.transport=bad_key
        self.assertEqual(p.plan_with_diagnostics("order something spicy",[],self.profile)[2],"provider_http_401")
        self.assertEqual(len(calls),1)

    def test_invalid_and_truncated_provider_responses_are_distinguished(self):
        p=self.planner({"action":"invented"})
        self.assertEqual(p.plan_with_diagnostics("something spicy",[],self.profile)[2],"provider_invalid_response")
        p.transport=lambda _ : {"choices":[{"finish_reason":"length","message":{"content":""}}]}
        self.assertEqual(p.plan_with_diagnostics("something spicy",[],self.profile)[2],"provider_output_truncated")

    def test_named_http_client_and_sanitized_403_classification(self):
        from io import BytesIO
        from unittest.mock import patch,MagicMock
        from urllib.error import HTTPError
        from backend.llm_planner import provider_http_status
        p=CompatiblePlanner(self.rules,"https://api.groq.com/openai/v1","openai/gpt-oss-20b","fake-local-test-key")
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"choices":[]}'
        with patch("backend.llm_planner.urllib.request.urlopen",return_value=response) as urlopen:
            p._send({"model":"test","messages":[]})
            request=urlopen.call_args.args[0]
            self.assertEqual(request.get_header("User-agent"),"Twiggy-Genie/0.1")
            self.assertEqual(request.get_header("Accept"),"application/json")
        edge=HTTPError("https://api.groq.com",403,"forbidden",None,BytesIO(b"error code: 1010 private data"))
        self.assertEqual(provider_http_status(edge),"provider_http_403_edge_1010")
        blocked=HTTPError("https://api.groq.com",403,"forbidden",None,BytesIO(b'{"error":{"message":"Model not allowed in project. Private details"}}'))
        self.assertEqual(provider_http_status(blocked),"provider_http_403_model_permission")
        unknown=HTTPError("https://api.groq.com",403,"forbidden",None,BytesIO(b"unclassified private detail"))
        self.assertEqual(provider_http_status(unknown),"provider_http_403")

    def test_telemetry_counts_tokens_even_for_invalid_plan(self):
        p=self.planner({"action":"invalid"})
        p.transport=lambda _:{"choices":[{"message":{"content":'{"action":"invalid"}'}}],"usage":{"prompt_tokens":900,"completion_tokens":64}}
        _,mode,status,usage=p.plan_with_telemetry("order something spicy",[],self.profile)
        self.assertEqual(mode,"deterministic")
        self.assertEqual(status,"provider_invalid_response")
        self.assertEqual((usage.attempts,usage.responses,usage.input_tokens,usage.output_tokens),(1,1,900,64))
        self.assertTrue(usage.usage_complete)
        _,_,_,next_usage=p.plan_with_telemetry("make it two",[],self.profile)
        self.assertEqual(next_usage.attempts,0)
        self.assertTrue(next_usage.usage_complete)
    def test_telemetry_missing_usage_is_not_complete(self):
        p=self.planner({"action":"order","min_spice":3})
        _,mode,_,usage=p.plan_with_telemetry("order spicy food",[],self.profile)
        self.assertEqual(mode,"llm")
        self.assertFalse(usage.usage_complete)
        self.assertEqual(usage.responses,1)


    def test_generic_meals_do_not_use_invented_selectors(self):
        for text in ("get me a light jain lunch","a vegetarian dinner without dairy under 350"):
            p=self.planner({"action":"order","query":"vegetarian dinner","cuisine":"North Indian",
                "requirements":{"exclude_allergens":["dairy"],"max_total":350}})
            plan,mode=p.plan_with_history(text,[],self.profile)
            self.assertEqual(mode,"llm")
            self.assertIsNone(plan.query)
            self.assertIsNone(plan.cuisine)
            self.assertIn("dairy",plan.requirements.exclude_allergens)
            self.assertEqual(plan.requirements.max_total,350)

    def test_named_unavailable_food_is_not_silently_replaced(self):
        p=self.planner({"action":"order","query":"sushi","cuisine":"Japanese"})
        plan,_=p.plan_with_history("a vegetarian sushi dinner",[],self.profile)
        self.assertEqual(plan.query,"sushi")
        self.assertEqual(plan.cuisine,"Japanese")

    def test_explicit_dish_does_not_get_inferred_cuisine(self):
        p=self.planner({"action":"order","query":"masala dosa","cuisine":"North Indian"})
        plan,_=p.plan_with_history("order masala dosa",[],self.profile)
        self.assertIsNone(plan.cuisine)
        plan,_=p.plan_with_history("order North Indian masala dosa",[],self.profile)
        self.assertEqual(plan.cuisine,"North Indian")

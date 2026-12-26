import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from backend.agent_planner import RulePlanner
from backend.llm_planner import CompatiblePlanner,configured_planner
from backend.models import Profile
from backend.provider_quota import ProviderQuota,QuotaLimits,QuotaBlocked
from backend.store import Store

class ProviderQuotaTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/"quota.sqlite3")
        self.now=100000.0
        self.clock=lambda:self.now
        self.rules=RulePlanner(["Pani Puri"])
        self.profile=Profile(city="Bengaluru",diet="veg")

    def guard(self,**kwargs):
        return ProviderQuota(self.store,QuotaLimits(**kwargs),self.clock)

    def reserve_status(self,guard,actor):
        try:
            guard.reserve(actor)
            return "ok"
        except QuotaBlocked as exc:
            return str(exc)

    def test_account_and_global_rolling_caps_and_recovery(self):
        g=self.guard(global_minute=2,account_minute=1,global_day=10)
        self.assertEqual(self.reserve_status(g,"a"),"ok")
        self.assertEqual(self.reserve_status(g,"a"),"provider_local_account_minute_limit")
        self.assertEqual(self.reserve_status(g,"b"),"ok")
        self.assertEqual(self.reserve_status(g,"fresh-account"),"provider_local_global_minute_limit")
        self.now+=60
        self.assertEqual(self.reserve_status(g,"fresh-account"),"ok")

    def test_daily_cap_survives_restart_and_new_accounts(self):
        g=self.guard(global_minute=10,global_day=2)
        g.reserve("a")
        g.reserve("b")
        self.now+=60
        restarted=self.guard(global_minute=10,global_day=2)
        self.assertEqual(self.reserve_status(restarted,"c"),"provider_local_global_day_limit")
        self.now+=86400
        self.assertEqual(self.reserve_status(restarted,"c"),"ok")

    def test_concurrent_reservations_cannot_overshoot(self):
        g=self.guard(global_minute=3,global_day=100)
        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses=list(pool.map(lambda n:self.reserve_status(g,str(n)),range(12)))
        self.assertEqual(statuses.count("ok"),3)
        self.assertEqual(statuses.count("provider_local_global_minute_limit"),9)

    def test_cooldown_is_shared_and_persists(self):
        g=self.guard()
        g.rate_limited()
        self.assertEqual(self.reserve_status(self.guard(),"b"),"provider_local_cooldown")
        self.now+=60
        self.assertEqual(self.reserve_status(g,"b"),"ok")

    def test_storage_failure_blocks_without_outbound_request(self):
        g=self.guard()
        with patch.object(self.store,"connection",side_effect=sqlite3.OperationalError("unavailable")):
            self.assertEqual(self.reserve_status(g,"a"),"provider_local_quota_unavailable")

    def planner(self,g,transport):
        return CompatiblePlanner(self.rules,"https://api.groq.com/openai/v1","openai/gpt-oss-20b",
            "fake-local-test-key",quota=g,transport=transport)

    def test_planner_fallback_is_zero_attempt_and_deterministic_edits_free(self):
        g=self.guard(global_minute=1,account_minute=1)
        sent=[]
        def transport(payload):
            sent.append(payload)
            return {"choices":[{"message":{"content":json.dumps({"action":"order","query":"Pani Puri"})}}],
                    "usage":{"prompt_tokens":100,"completion_tokens":20}}
        p=self.planner(g,transport)
        _,mode,status,usage=p.plan_with_telemetry("order pani puri",[],self.profile,actor_id="a")
        self.assertEqual((mode,status,usage.attempts),("llm","provider_ok",1))
        _,mode,status,usage=p.plan_with_telemetry("order pani puri",[],self.profile,actor_id="b")
        self.assertEqual((mode,status,usage.attempts),("deterministic","provider_local_global_minute_limit",0))
        self.assertTrue(usage.usage_complete)
        _,_,status,usage=p.plan_with_telemetry("make it two",[],self.profile,actor_id="a")
        self.assertEqual((status,usage.attempts),("not_needed",0))
        self.assertEqual(len(sent),1)

    def test_400_retry_reserves_separately(self):
        g=self.guard(global_minute=1)
        sent=[]
        def transport(payload):
            sent.append(payload)
            raise HTTPError("https://api.groq.com",400,"redacted",None,None)
        p=self.planner(g,transport)
        _,mode,status,usage=p.plan_with_telemetry("order pani puri",[],self.profile,actor_id="a")
        self.assertEqual((mode,status,usage.attempts),("deterministic","provider_local_global_minute_limit",1))
        self.assertFalse(usage.usage_complete)
        self.assertEqual(len(sent),1)

    def test_real_429_starts_shared_cooldown(self):
        sent=[]
        def transport(payload):
            sent.append(payload)
            raise HTTPError("https://api.groq.com",429,"redacted",None,None)
        p=self.planner(self.guard(),transport)
        self.assertEqual(p.plan_with_telemetry("order pani puri",[],self.profile,actor_id="a")[2],"provider_http_429")
        _,_,status,usage=p.plan_with_telemetry("order pani puri",[],self.profile,actor_id="b")
        self.assertEqual((status,usage.attempts),("provider_local_cooldown",0))
        self.assertEqual(len(sent),1)

    def test_enabled_guard_never_silently_bypassed(self):
        env={"LLM_BASE_URL":"https://api.groq.com/openai/v1","LLM_API_KEY":"fake-local-test-key",
             "LLM_MODEL":"openai/gpt-oss-20b","LLM_QUOTA_ENABLED":"1"}
        with patch.dict("os.environ",env,clear=True):
            self.assertIs(configured_planner(self.rules),self.rules)
            self.assertIsInstance(configured_planner(self.rules,self.store).quota,ProviderQuota)
        with patch.dict("os.environ",env|{"LLM_QUOTA_GLOBAL_DAY":"0"},clear=True):
            self.assertIs(configured_planner(self.rules,self.store),self.rules)

    def test_missing_actor_does_not_reserve(self):
        self.assertEqual(self.reserve_status(self.guard(),None),"provider_local_quota_missing_actor")

    def test_agent_uses_authenticated_account_for_shared_guard(self):
        from backend.main import create_app
        from backend.agent_models import ChatRequest
        app=create_app(Path(self.temp.name)/"agent.sqlite3")
        store=app.state.store
        guard=ProviderQuota(store,QuotaLimits(global_minute=1),self.clock)
        calls=[]
        def transport(payload):
            calls.append(payload)
            return {"choices":[{"message":{"content":"{\"action\":\"order\",\"query\":\"Pani Puri\"}"}}],
                    "usage":{"prompt_tokens":100,"completion_tokens":20}}
        app.state.agent.planner=CompatiblePlanner(app.state.agent.planner,"https://api.groq.com/openai/v1",
            "openai/gpt-oss-20b","fake-local-test-key",quota=guard,transport=transport)
        first=store.authenticate(store.create_user(self.profile))
        other=store.authenticate(store.create_user(self.profile))
        reply=app.state.agent.chat(first,ChatRequest(message="order pani puri"))
        self.assertEqual(reply.planner_status,"provider_ok")
        self.assertIsNone(reply.order)
        second=app.state.agent.chat(other,ChatRequest(message="order pani puri"))
        self.assertEqual(second.planner_status,"provider_local_global_minute_limit")
        self.assertEqual(second.provider_usage.attempts,0)
        self.assertIsNone(second.order)
        self.assertEqual(len(calls),1)
        with store.connection() as db:
            row=db.execute("SELECT actor_digest FROM provider_attempt_budget").fetchone()
            import hashlib
            self.assertEqual(row["actor_digest"],hashlib.sha256(first.id.encode()).hexdigest())

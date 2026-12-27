import io
import json
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs

from backend.agent_models import ChatRequest
from backend.agent_planner import RulePlanner
from backend.llm_planner import CompatiblePlanner
from backend.main import create_app
from backend.models import CITY_CENTERS,Profile
from backend.weather_context import Weather,WeatherService,fetch_weather


class WeatherContextTests(unittest.TestCase):
    def test_fixed_city_request_and_stale_validation(self):
        data={"current":{"temperature_2m":31.5,"weather_code":0,"time":int(time.time())},"current_units":{"temperature_2m":"°C"}}
        def reply(request,timeout):
            params=parse_qs(urlsplit(request.full_url).query)
            self.assertEqual(urlsplit(request.full_url).hostname,"api.open-meteo.com")
            self.assertEqual(tuple(float(params[k][0]) for k in ("latitude","longitude")),CITY_CENTERS["Delhi"])
            self.assertEqual(timeout,3)
            return io.BytesIO(json.dumps(data).encode())
        with patch("backend.weather_context.urlopen",side_effect=reply):
            self.assertEqual(fetch_weather("Delhi").kind,"hot")
            data["current"]["time"]-=10000
            with self.assertRaises(ValueError):fetch_weather("Delhi")

    def test_cache_success_failure_and_disabled(self):
        clock=[100];calls=[]
        def fetch(city):
            calls.append(city)
            if city=="Mumbai":raise TimeoutError()
            return Weather(16,0)
        service=WeatherService(fetch,clock=lambda:clock[0],enabled=True)
        self.assertEqual(service.get("Delhi").kind,"cool")
        self.assertEqual(service.get("Delhi").kind,"cool")
        self.assertIsNone(service.get("Mumbai"));self.assertIsNone(service.get("Mumbai"))
        self.assertEqual(calls,["Delhi","Mumbai"])
        clock[0]+=121;self.assertIsNone(service.get("Mumbai"));self.assertEqual(calls.count("Mumbai"),2)
        self.assertIsNone(WeatherService(fetch,enabled=False).get("Delhi"))
        self.assertIsNone(service.get("unknown city"))

    def test_opt_in_read_only_and_fallback(self):
        rules=RulePlanner(["Masala Dosa"])
        self.assertEqual(rules.plan("Suggest food for the current weather").action,"weather_suggestion")
        self.assertNotEqual(rules.plan("Order masala dosa for this weather").action,"weather_suggestion")
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"weather.sqlite3")
            agent=app.state.agent
            user=app.state.store.authenticate(app.state.store.create_user(Profile(city="Bengaluru",diet="veg",allergens=["peanut"],budget=500,address="private test address")))
            calls=[]
            def fetch(city):
                calls.append(city);return Weather(32,61)
            agent.weather=WeatherService(fetch,enabled=True)
            def no_provider(_):self.fail("Weather suggestions must not use the LLM")
            agent.planner=CompatiblePlanner(agent.planner,"https://example.invalid/v1","test-model","fake-local-test-key",transport=no_provider)
            request=ChatRequest(message="Suggest food for the current weather under 300 no dairy")
            result=agent.chat(user,request)
            self.assertEqual(calls,["Bengaluru"])
            self.assertIn("rainy",result.text);self.assertIn("Open-Meteo",result.text)
            self.assertTrue(result.suggestions);self.assertFalse(result.cart.items);self.assertIsNone(result.order)
            self.assertEqual(result.provider_usage.attempts,0)
            for pick in result.suggestions:
                dish=agent.facade.catalogue.catalogue.dishes[pick.dish_id]
                self.assertFalse({"peanut","dairy"}&set(dish.allergens));self.assertLessEqual(pick.price,300)
                self.assertEqual(dish.veg_type,"veg")
            agent.weather=WeatherService(enabled=False)
            result=agent.chat(user,request)
            self.assertIn("Weather unavailable",result.text);self.assertNotIn("°C",result.text)
            self.assertTrue(result.suggestions);self.assertFalse(result.cart.items)

    def test_hosted_probe_distinguishes_weather_from_safe_fallback(self):
        from scripts.weather_smoke import MESSAGE,PROFILE,validate_reply
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"probe.sqlite3")
            agent=app.state.agent
            user=app.state.store.authenticate(app.state.store.create_user(PROFILE))
            agent.weather=WeatherService(lambda city:Weather(31,0),enabled=True)
            result=agent.chat(user,ChatRequest(message=MESSAGE))
            self.assertEqual(validate_reply(result.model_dump(mode="json"),app.state.catalogue.catalogue),(31,"hot"))
            agent.weather=WeatherService(enabled=False)
            result=agent.chat(user,ChatRequest(message=MESSAGE))
            self.assertIsNone(validate_reply(result.model_dump(mode="json"),app.state.catalogue.catalogue))
            invalid=result.model_dump(mode="json")
            invalid["suggestions"][0]["price"]=1
            with self.assertRaisesRegex(AssertionError,"Budget or price mismatch"):
                validate_reply(invalid,app.state.catalogue.catalogue)

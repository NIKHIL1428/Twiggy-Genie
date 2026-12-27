from datetime import datetime, timezone
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.agent_models import ChatRequest
from backend.agent_planner import RulePlanner
from backend.llm_planner import CompatiblePlanner
from backend.main import create_app
from backend.meal_context import current_meal, IST
from backend.models import Profile


class MealContextTests(unittest.TestCase):
    def test_indian_local_time_boundaries(self):
        for hour, period in ((0,"late-night snack"),(5,"breakfast"),(11,"lunch"),(16,"evening snack"),(19,"dinner"),(23,"late-night snack")):
            self.assertEqual(current_meal(datetime(2026,12,27,hour,tzinfo=IST)),period)
        self.assertEqual(current_meal(datetime(2026,12,27,6,tzinfo=timezone.utc)),"lunch")

    def test_explicit_period_and_named_dish_unchanged(self):
        rules=RulePlanner(["Masala Dosa"])
        self.assertEqual(rules.plan("Suggest food for right now").query,"now")
        self.assertEqual(rules.plan("Suggest a vegetarian lunch").action,"meal_suggestion")
        self.assertEqual(rules.plan("Suggest breakfast").query,"breakfast")
        self.assertEqual(rules.plan("Suggest masala dosa for breakfast").query,"masala dosa")
        self.assertNotEqual(rules.plan("order breakfast").action,"meal_suggestion")

    def test_current_time_suggestions_obey_profile_and_never_mutate(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"context.sqlite3")
            agent=app.state.agent
            store=agent.facade.store
            user=store.authenticate(store.create_user(Profile(city="Bengaluru",diet="jain",allergens=["peanut"],budget=400)))
            rules=agent.planner
            def no_provider(_):
                self.fail("Meal suggestions must never call the LLM")
            agent.planner=CompatiblePlanner(rules,"https://example.invalid/v1","test-model","fake-local-test-key",transport=no_provider)
            with patch("backend.agent.current_meal",return_value="breakfast"):
                reply=agent.chat(user,ChatRequest(message="Suggest food for right now under 300 no dairy"))
            self.assertIn("breakfast",reply.text)
            self.assertIn("Nothing has been added",reply.text)
            self.assertEqual(reply.provider_usage.attempts,0)
            self.assertEqual(reply.mode,"deterministic")
            self.assertFalse(reply.cart.items)
            self.assertFalse(reply.confirmation_required)
            self.assertIsNone(reply.order)
            self.assertTrue(any(t.name=="search_restaurants" for t in reply.trace))
            # Inspect the actual shared tool filters rather than trusting the reply alone.
            with patch.object(agent.facade,"search_restaurants",wraps=agent.facade.search_restaurants) as search:
                agent.chat(user,ChatRequest(message="Suggest lunch under 300 no dairy"))
                filters=search.call_args.args[1]
                self.assertEqual(filters.max_price,300)
                self.assertIn("dairy",filters.exclude_allergens)
                results=agent.facade.catalogue.search(user.profile,filters)
                for row in results:
                    for item in row.suggested_dishes:
                        self.assertTrue(item.dish.jain_friendly)
                        self.assertFalse({"peanut","dairy"}&set(item.dish.allergens))
                        self.assertLessEqual(item.dish.price,300)
            self.assertFalse(agent.facade.list_orders(user,10).orders)

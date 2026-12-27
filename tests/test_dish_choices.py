import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.agent_models import ChatRequest
from backend.main import create_app
from backend.models import Profile
from backend.cart import AddItem


class DishChoiceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app=create_app(Path(temp.name)/"choices.sqlite3")
        self.agent=self.app.state.agent
        self.store=self.app.state.store
        self.profile=Profile(city="Bengaluru",diet="veg",allergens=["peanut"],budget=500)
        self.token=self.store.create_user(self.profile)
        self.user=self.store.authenticate(self.token)

    def suggest(self):
        return self.agent.chat(self.user,ChatRequest(message="Suggest breakfast under 300 no dairy"))

    def select(self,reply,choice,user=None,conversation=None):
        return self.agent.chat(user or self.user,ChatRequest(message="Add selected dish",conversation_id=conversation or reply.conversation_id,selection_id=choice.selection_id))

    def test_exact_selection_preserves_constraints_and_requires_yes(self):
        reply=self.suggest()
        self.assertTrue(reply.suggestions)
        self.assertFalse(reply.cart.items)
        self.assertEqual(self.agent.history(self.user,reply.conversation_id).suggestions,reply.suggestions)
        choice=reply.suggestions[0]
        selected=self.select(reply,choice)
        self.assertEqual(selected.cart.items[0].dish.id,choice.dish_id)
        self.assertEqual(selected.cart.items[0].quantity,choice.quantity)
        self.assertEqual(selected.cart.total,choice.price*choice.quantity)
        self.assertLessEqual(selected.cart.total,300)
        self.assertIn("dairy",selected.cart.limits.exclude_allergens)
        self.assertFalse({"dairy","peanut"}&set(selected.cart.items[0].dish.allergens))
        self.assertIsNone(selected.order)
        self.assertTrue(selected.confirmation_required)
        self.assertFalse(selected.suggestions)
        self.assertEqual(selected.provider_usage.attempts,0)
        self.assertFalse(self.agent.facade.list_orders(self.user,10).orders)
        confirmed=self.agent.chat(self.user,ChatRequest(message="yes",conversation_id=reply.conversation_id))
        self.assertEqual(confirmed.order.status,"PLACED")

    def test_replayed_or_cross_conversation_choice_is_rejected(self):
        reply=self.suggest();choice=reply.suggestions[0]
        other=self.store.authenticate(self.store.create_user(self.profile))
        separate=self.agent.chat(other,ChatRequest(message="show cart"))
        denied=self.select(reply,choice,user=other,conversation=separate.conversation_id)
        self.assertFalse(denied.cart.items)
        first=self.select(reply,choice)
        replay=self.select(reply,choice)
        self.assertEqual(first.cart.total,replay.cart.total)
        self.assertIsNone(replay.order)
        self.assertIn("no longer current",replay.text)

    def test_expired_and_cart_revision_changed_suggestions_are_rejected(self):
        reply=self.suggest();choice=reply.suggestions[0]
        with patch("backend.agent.time.time",return_value=10**12):
            result=self.select(reply,choice)
        self.assertFalse(result.cart.items)
        reply=self.suggest();choice=reply.suggestions[0]
        self.agent.facade.cart.add(self.user.id,AddItem(dish_id=choice.dish_id))
        result=self.select(reply,choice)
        self.assertEqual(result.cart.items[0].quantity,1)
        self.assertIn("no longer current",result.text)

    def test_changed_profile_is_revalidated(self):
        reply=self.suggest();choice=reply.suggestions[0]
        self.store.update_profile(self.user.id,self.profile.model_copy(update={"budget":1}))
        self.user=self.store.authenticate(self.token)
        result=self.select(reply,choice)
        self.assertFalse(result.cart.items)
        self.assertIsNone(result.order)
        self.assertFalse(result.confirmation_required)

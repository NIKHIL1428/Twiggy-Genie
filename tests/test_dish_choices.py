import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.agent_models import ChatRequest
from backend.main import create_app
from backend.models import Profile
from backend.cart import AddItem, Requirements
from backend.search import SearchFilters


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

    def test_unavailable_exact_dish_offers_safe_explicit_alternatives(self):
        profile=Profile(city="Delhi",diet="nonveg",allergens=["peanut"],budget=600)
        user=self.store.authenticate(self.store.create_user(profile))
        reply=self.agent.chat(user,ChatRequest(message="chicken biryani for two under 500"))
        self.assertIn("exact match",reply.text)
        self.assertTrue(reply.suggestions)
        self.assertFalse(reply.cart.items)
        self.assertFalse(reply.confirmation_required)
        self.assertTrue(all(p.quantity==2 and p.price*2<=500 for p in reply.suggestions))
        choice=reply.suggestions[0]
        selected=self.agent.chat(user,ChatRequest(message="option 1",conversation_id=reply.conversation_id))
        self.assertEqual(selected.cart.items[0].dish.id,choice.dish_id)
        self.assertEqual(selected.cart.items[0].quantity,2)
        self.assertNotIn("peanut",selected.cart.items[0].dish.allergens)
        self.assertTrue(selected.confirmation_required)
        self.assertIsNone(selected.order)
        self.assertEqual(selected.provider_usage.attempts,0)
        self.assertEqual(self.agent.chat(user,ChatRequest(message="yes",conversation_id=reply.conversation_id)).order.status,"PLACED")

    def test_related_alternatives_prioritize_requested_ingredient(self):
        for city in ("Delhi","Pune"):
            with self.subTest(city=city):
                profile=Profile(city=city,diet="nonveg",allergens=["peanut"],budget=600)
                user=self.store.authenticate(self.store.create_user(profile))
                reply=self.agent.chat(user,ChatRequest(message="chicken biryani for two under 500"))
                self.assertTrue(reply.suggestions,reply.text)
                self.assertIn("similar main ingredient",reply.text)
                self.assertTrue(all("chicken" in p.name.casefold() and p.quantity==2
                                    and p.price*2<=500 for p in reply.suggestions))
                self.assertFalse(reply.cart.items)
                self.assertIsNone(reply.order)
                self.assertFalse(reply.confirmation_required)
                self.assertTrue(all("peanut" not in self.agent.facade.catalogue.catalogue.dishes[p.dish_id].allergens
                                    for p in reply.suggestions))
                result=self.agent.chat(user,ChatRequest(message="option 1",conversation_id=reply.conversation_id))
                self.assertEqual(result.cart.items[0].dish.id,reply.suggestions[0].dish_id)
                self.assertTrue(result.confirmation_required)
                self.assertIsNone(result.order)

    def test_no_eligible_dessert_explains_other_food_or_no_match(self):
        for city in ("Mumbai","Hyderabad"):
            with self.subTest(city=city):
                profile=Profile(city=city,diet="veg",allergens=["tree_nut"])
                user=self.store.authenticate(self.store.create_user(profile))
                reply=self.agent.chat(user,ChatRequest(message="a dessert under 150"))
                self.assertFalse(reply.cart.items)
                self.assertIsNone(reply.order)
                self.assertFalse(reply.confirmation_required)
                if reply.suggestions:
                    self.assertIn("outside the requested cuisine",reply.text)
                    self.assertTrue(all(x.price<=150 and x.veg_type=="veg" and
                        "tree_nut" not in self.agent.facade.catalogue.catalogue.dishes[x.dish_id].allergens
                        for x in reply.suggestions))
                else:
                    self.assertIn("INR 150",reply.text)
                    self.assertIn("Nothing was added",reply.text)

    def test_typed_option_inherits_allergy_budget_and_eta_constraints(self):
        reply=self.agent.chat(self.user,ChatRequest(message="suggest food under 300 no dairy within 45 minutes spicy"))
        self.assertGreaterEqual(len(reply.suggestions),2,reply.text)
        choice=reply.suggestions[1]
        result=self.agent.chat(self.user,ChatRequest(message="second one",conversation_id=reply.conversation_id))
        self.assertEqual(result.cart.items[0].dish.id,choice.dish_id)
        self.assertLessEqual(result.cart.total,300)
        self.assertLessEqual(result.cart.eta_minutes,45)
        self.assertFalse({"dairy","peanut"}&set(result.cart.items[0].dish.allergens))
        self.assertIsNone(result.order)

    def test_out_of_range_typed_option_cannot_mutate_cart(self):
        reply=self.suggest()
        result=self.agent.chat(self.user,ChatRequest(message="option 9",conversation_id=reply.conversation_id))
        self.assertFalse(result.cart.items)
        self.assertIsNone(result.order)
        self.assertFalse(result.confirmation_required)
        self.assertEqual(result.suggestions,reply.suggestions)
        fresh=self.agent.chat(self.user,ChatRequest(message="option 1",conversation_id=reply.conversation_id))
        self.assertTrue(fresh.confirmation_required)
        replay=self.agent.chat(self.user,ChatRequest(message="add option 1",conversation_id=reply.conversation_id))
        self.assertEqual(replay.cart.total,fresh.cart.total)
        self.assertIsNone(replay.order)
        self.assertEqual(replay.provider_usage.attempts,0)

    def test_concurrent_cart_edit_cannot_apply_stale_choice(self):
        reply=self.suggest(); choice=reply.suggestions[0]
        facade=self.agent.facade
        original=facade.add_to_cart
        def competing_edit(user,request,expected_revision=None):
            facade.cart.add(user.id,AddItem(dish_id=choice.dish_id))
            return original(user,request,expected_revision)
        with patch.object(facade,"add_to_cart",side_effect=competing_edit):
            result=self.select(reply,choice)
        self.assertEqual(result.cart.items[0].quantity,1)
        self.assertFalse(result.confirmation_required)
        self.assertIsNone(result.order)

    def test_regular_search_respects_existing_tighter_cart_diet_and_eta(self):
        profile=Profile(city="Bengaluru",diet="nonveg",budget=10000)
        user=self.store.authenticate(self.store.create_user(profile))
        rows=self.app.state.catalogue.search(profile,SearchFilters(diet="jain",max_eta_minutes=45,limit=100))
        dish=rows[0].suggested_dishes[0].dish
        self.agent.facade.cart.add(user.id,AddItem(dish_id=dish.id,requirements=Requirements(diet="jain",max_eta_minutes=45)))
        reply=self.agent.chat(user,ChatRequest(message="suggest veg food"))
        self.assertTrue(reply.suggestions,reply.text)
        for choice in reply.suggestions:
            item=self.agent.facade.catalogue.catalogue.dishes[choice.dish_id]
            self.assertTrue(item.jain_friendly and item.veg_type=="veg")
            self.assertLessEqual(choice.eta_minutes,45)
            self.assertEqual(item.restaurant_id,dish.restaurant_id)

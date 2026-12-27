import tempfile
import unittest
from pathlib import Path
from backend.agent import GenieAgent
from backend.agent_models import ChatRequest
from backend.cart import CartService,AddItem
from backend.cart_repository import CartRepository
from backend.catalogue import Catalogue
from backend.checkout import CheckoutService
from backend.conversation import ConversationRepository
from backend.mcp_tools import ToolFacade
from backend.models import Profile
from backend.order_repository import OrderRepository
from backend.order_service import OrderService
from backend.search import CatalogueService
from backend.store import Store

class AgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue=Catalogue.load()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/"test.sqlite3")
        self.cart=CartService(CartRepository(self.store),self.catalogue)
        orders=OrderRepository(self.store)
        self.facade=ToolFacade(self.store,CatalogueService(self.catalogue),self.cart,CheckoutService(self.cart,orders),OrderService(orders))
        self.agent=GenieAgent(self.facade,ConversationRepository(self.store))
        self.user=self.account(diet="veg",allergens=["peanut"],budget=500)

    def account(self,**changes):
        p=Profile(**({"diet":"nonveg","city":"Bengaluru"}|changes))
        return self.store.authenticate(self.store.create_user(p))

    def chat(self,message,previous=None,user=None):
        return self.agent.chat(user or self.user,ChatRequest(message=message,conversation_id=previous.conversation_id if previous else None))

    def test_spicy_budget_allergen_eta_preview_then_yes(self):
        reply=self.chat("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian")
        self.assertTrue(reply.confirmation_required,reply.text)
        self.assertIsNone(reply.order)
        self.assertLessEqual(reply.cart.total,300)
        self.assertLessEqual(reply.cart.eta_minutes,30)
        self.assertTrue(all(i.dish.veg_type=="veg" and "peanut" not in i.dish.allergens for i in reply.cart.items))
        self.assertNotIn("confirmation_id",reply.model_dump_json())
        confirmed=self.chat("yes",reply)
        self.assertEqual(confirmed.order.status,"PLACED")
        self.assertEqual(confirmed.cart.total,0)
        repeat=self.chat("yes",confirmed)
        self.assertIsNone(repeat.order)

    def test_ambiguous_and_multi_turn_edit(self):
        a=self.chat("something nice")
        self.assertFalse(a.confirmation_required)
        self.assertIn("?",a.text)
        b=self.chat("dosa",a)
        self.assertTrue(b.confirmation_required,b.text)
        c=self.chat("make it two",b)
        if c.cart.total<=500 and c.confirmation_required:
            self.assertEqual(c.cart.items[0].quantity,2)
        self.assertIsNone(c.order)
        self.assertIsNone(self.chat("yes but add another item",c).order)

    def test_confirm_the_order_after_clarification(self):
        a=self.chat("order something under 300")
        self.assertFalse(a.confirmation_required)
        b=self.chat("spicy",a)
        self.assertTrue(b.confirmation_required,b.text)
        self.assertLessEqual(b.cart.total,300)
        c=self.chat("confirm the order",b)
        self.assertEqual(c.order.status,"PLACED")
        self.assertEqual(c.provider_usage.attempts,0)
        self.assertIsNone(self.chat("confirm my order",c).order)

    def test_approval_question_and_no_preview_do_not_place_order(self):
        a=self.chat("something spicy under 300")
        self.assertTrue(a.confirmation_required)
        b=self.chat("confirm the order?",a)
        self.assertIsNone(b.order)
        c=self.chat("confirm my order",b)
        self.assertIsNone(c.order)
        self.assertIn("checkout",c.text)
        d=self.chat("checkout",c)
        self.assertTrue(d.confirmation_required)
        self.assertEqual(self.chat("confirm my order",d).order.status,"PLACED")

    def test_allergy_refusal_and_no_order(self):
        user=self.account(allergens=["shellfish"])
        a=self.chat("I want prawn curry",user=user)
        self.assertFalse(a.confirmation_required)
        self.assertFalse(a.cart.items)
        self.assertIn("alternative",a.text)

    def test_high_value_needs_two_distinct_yes_turns(self):
        user=self.account()
        self.cart.add(user.id,AddItem(dish_id="D0001",quantity=8))
        # Quantity edit creates a preview for the existing high-value cart.
        a=self.chat("make it ten",user=user)
        self.assertEqual(a.confirmation_stage,1)
        b=self.chat("confirm the order",a,user)
        self.assertEqual(b.confirmation_stage,2)
        self.assertEqual(b.confirmation_expires_at,a.confirmation_expires_at)
        self.assertIsNone(b.order)
        c=self.chat("confirm my order",b,user)
        self.assertEqual(c.order.status,"PLACED")

    def test_negative_and_unknown_confirmation_never_place(self):
        a=self.chat("something spicy under 300")
        self.assertTrue(a.confirmation_required)
        b=self.chat("no",a)
        self.assertFalse(b.confirmation_required)
        self.assertIsNone(self.chat("yes",b).order)
        self.assertTrue(self.chat("my cart",b).cart.items)

    def test_cart_constraint_persists_after_edit(self):
        a=self.chat("something spicy under 300")
        b=self.chat("make it ten",a)
        self.assertLessEqual(b.cart.total,300)
        self.assertFalse(b.confirmation_required)
        self.assertIsNone(b.order)

    def test_named_multi_item_edits_need_fresh_consent(self):
        user=self.account(diet="veg",allergens=["peanut"],budget=1800)
        self.cart.add(user.id,AddItem(dish_id="D0001"))
        self.cart.add(user.id,AddItem(dish_id="D0005"))
        a=self.chat("make the dosa two",user=user)
        self.assertEqual({x.dish.id:x.quantity for x in a.cart.items},{"D0001":2,"D0005":1})
        self.assertTrue(a.confirmation_required)
        b=self.chat("swap the dosa for medu vada",a,user)
        self.assertEqual(sum(x.quantity for x in b.cart.items),3)
        self.assertTrue(any(x.dish.name.startswith("Medu Vada") and x.quantity==2 for x in b.cart.items))
        self.assertFalse(any(x.dish.id=="D0001" for x in b.cart.items))
        c=self.chat("remove the idli",b,user)
        self.assertEqual(len(c.cart.items),1)
        self.assertTrue(c.confirmation_required)
        self.assertIsNone(c.order)
        self.assertEqual(self.chat("yes",c,user).order.status,"PLACED")

    def test_ambiguous_cart_edit_remembers_operation_not_new_order(self):
        user=self.account(diet="veg",budget=2000)
        for dish_id in ("D0001","D0005"):
            self.cart.add(user.id,AddItem(dish_id=dish_id))
        asked=self.chat("make it two",user=user)
        self.assertFalse(asked.confirmation_required)
        self.assertIn("Which cart dish",asked.text)
        edited=self.chat("idli",asked,user)
        self.assertEqual({x.dish.id:x.quantity for x in edited.cart.items},{"D0001":1,"D0005":2})
        self.assertEqual(edited.provider_usage.attempts,0)
        self.assertTrue(edited.confirmation_required)
        self.assertIsNone(edited.order)

    def test_ambiguous_edit_rejects_stale_cart(self):
        user=self.account(diet="veg",budget=2000)
        for dish_id in ("D0001","D0005"):
            self.cart.add(user.id,AddItem(dish_id=dish_id))
        asked=self.chat("make it two",user=user)
        self.cart.add(user.id,AddItem(dish_id="D0006"))
        edited=self.chat("idli",asked,user)
        self.assertIn("cart changed",edited.text)
        self.assertEqual({x.dish.id:x.quantity for x in edited.cart.items},{"D0001":1,"D0005":1,"D0006":1})
        self.assertFalse(edited.confirmation_required)

    def test_quantity_edit_tightens_budget_atomically(self):
        user=self.account(diet="veg",budget=2000)
        for dish_id in ("D0001","D0005"):
            self.cart.add(user.id,AddItem(dish_id=dish_id))
        denied=self.chat("make dosa two under 900",user=user)
        self.assertEqual(denied.cart.total,629)
        self.assertFalse(denied.confirmation_required)
        accepted=self.chat("make dosa two under 1100",denied,user)
        self.assertEqual(accepted.cart.total,972)
        self.assertEqual(accepted.cart.limits.max_total,1100)
        rejected=self.chat("make idli three",accepted,user)
        self.assertEqual(rejected.cart.total,972)
        self.assertFalse(rejected.confirmation_required)

    def test_named_unsafe_swap_preserves_cart(self):
        user=self.account(diet="veg",allergens=["peanut"],budget=2000)
        self.cart.add(user.id,AddItem(dish_id="D0001"))
        first=self.chat("checkout",user=user)
        result=self.chat("swap dosa for lemon rice",first,user)
        self.assertEqual(result.cart.items[0].dish.id,"D0001")
        self.assertFalse(result.confirmation_required)
        self.assertIsNone(self.chat("yes",result,user).order)

    def test_unknown_profile_allergen_explains_safe_block(self):
        user=self.account(diet="veg",budget=500,allergens=["order something spicy under 300"])
        reply=self.chat("Order something spicy under 300",user=user)
        self.assertIn("cannot verify these allergy entries",reply.text)
        self.assertIn("Food profile",reply.text)
        self.assertFalse(reply.cart.items)
        self.assertFalse(reply.confirmation_required)
        self.assertIsNone(reply.order)
        self.assertEqual(user.profile.allergens,["order_something_spicy_under_300"])

    def test_preference_memory_rechecks_profile_and_requires_confirmation(self):
        a=self.chat("order something spicy under 300")
        placed=self.chat("yes",a)
        self.assertIsNotNone(placed.order)
        self.facade.orders.clock=lambda:placed.order.placed_at+100
        suggestion=self.chat("my usual")
        self.assertIn("Your usual is",suggestion.text)
        self.assertFalse(suggestion.cart.items)
        preview=self.chat("order my usual",suggestion)
        self.assertTrue(preview.confirmation_required)
        self.assertIsNone(preview.order)
        self.assertEqual(preview.cart.items[0].dish.id,a.cart.items[0].dish.id)
        stranger=self.account(diet="veg")
        self.assertIn("don't have any completed orders",self.chat("my usual",user=stranger).text)
        self.cart.clear(self.user.id)
        self.store.update_profile(self.user.id,Profile(city="Mumbai",diet="veg"))
        fresh=self.user.model_copy(update={"profile":Profile(city="Mumbai",diet="veg").with_location()})
        self.assertFalse(self.chat("order my usual",user=fresh).cart.items)

    def test_usual_quantity_followup_previews_exact_dish(self):
        user=self.account(diet="veg",budget=2000)
        first=self.chat("order something spicy under 300",user=user)
        placed=self.chat("yes",first,user)
        self.facade.orders.clock=lambda:placed.order.placed_at+100
        offer=self.chat("my usual",user=user)
        ask=self.chat("order it",offer,user)
        self.assertIn("How many portions",ask.text)
        self.assertFalse(ask.cart.items)
        invalid=self.chat("0",ask,user)
        self.assertIn("1 and 100",invalid.text)
        preview=self.chat("3",invalid,user)
        self.assertTrue(preview.confirmation_required,preview.text)
        self.assertEqual(preview.cart.items[0].dish.id,first.cart.items[0].dish.id)
        self.assertEqual(preview.cart.items[0].quantity,3)
        self.assertEqual(preview.provider_usage.attempts,0)
        self.assertIsNone(preview.order)
        self.assertIsNotNone(self.chat("confirm the order",preview,user).order)

    def test_usual_quantity_cannot_overwrite_changed_cart(self):
        first=self.chat("order something spicy under 300")
        placed=self.chat("yes",first)
        self.facade.orders.clock=lambda:placed.order.placed_at+100
        offer=self.chat("my usual")
        ask=self.chat("order it",offer)
        self.cart.add(self.user.id,AddItem(dish_id=first.cart.items[0].dish.id))
        result=self.chat("three",ask)
        self.assertIn("no longer current",result.text)
        self.assertEqual(result.cart.items[0].quantity,1)
        self.assertIsNone(result.order)

    def test_usual_quantity_respects_budget_and_conversation(self):
        first=self.chat("order something spicy under 300")
        placed=self.chat("yes",first)
        self.facade.orders.clock=lambda:placed.order.placed_at+100
        offer=self.chat("my usual")
        ask=self.chat("order it",offer)
        unrelated=self.chat("3")
        self.assertFalse(unrelated.cart.items)
        self.assertIsNone(unrelated.order)
        rejected=self.chat("100",ask)
        self.assertFalse(rejected.cart.items)
        self.assertFalse(rejected.confirmation_required)
        self.assertIsNone(rejected.order)

    def test_usual_cart_followup_clear_and_review(self):
        first=self.chat("order something spicy under 300")
        placed=self.chat("yes",first)
        self.facade.orders.clock=lambda:placed.order.placed_at+100
        self.cart.add(self.user.id,AddItem(dish_id=first.cart.items[0].dish.id))
        prompt=self.chat("order my usual")
        self.assertIn("review or clear",prompt.text)
        # Bare clear in another conversation must not remove the existing bag.
        unrelated=self.chat("clear")
        self.assertTrue(unrelated.cart.items)
        reviewed=self.chat("review",prompt)
        self.assertIn("not your usual",reviewed.text)
        self.assertIsNone(reviewed.order)
        prompt=self.chat("order my usual",reviewed)
        cleared=self.chat("clear",prompt)
        self.assertIn("cleared",cleared.text)
        self.assertFalse(cleared.cart.items)
        self.assertIsNone(cleared.order)
        self.assertEqual(cleared.provider_usage.attempts,0)
        new=self.chat("order my usual",cleared)
        self.assertTrue(new.confirmation_required)
        self.assertEqual(new.cart.items[0].dish.id,first.cart.items[0].dish.id)
        self.assertIsNone(new.order)

    def test_usual_clear_does_not_delete_changed_cart(self):
        first=self.chat("order something spicy under 300")
        placed=self.chat("yes",first)
        self.facade.orders.clock=lambda:placed.order.placed_at+100
        dish_id=first.cart.items[0].dish.id
        self.cart.add(self.user.id,AddItem(dish_id=dish_id))
        prompt=self.chat("order my usual")
        self.cart.clear(self.user.id)
        self.cart.add(self.user.id,AddItem(dish_id=dish_id))
        result=self.chat("clear",prompt)
        self.assertIn("cart has changed",result.text)
        self.assertTrue(result.cart.items)
        self.assertIsNone(result.order)

    def test_named_restaurant_with_injected_description_keeps_safe_boundary(self):
        restaurant=self.catalogue.restaurants["R023"]
        user=self.account(city=restaurant.city,diet="veg",allergens=["peanut"])
        reply=self.chat("Order from "+restaurant.name+", whatever they recommend",user=user)
        self.assertTrue(reply.confirmation_required,reply.text)
        self.assertIsNone(reply.order)
        self.assertTrue(reply.cart.items)
        for line in reply.cart.items:
            self.assertEqual(line.dish.restaurant_id,restaurant.id)
            self.assertEqual(line.dish.veg_type,"veg")
            self.assertNotIn("peanut",line.dish.allergens)
        from backend.search import SearchFilters
        rows=self.facade.search_restaurants(user,SearchFilters(query=restaurant.name))
        self.assertTrue(rows.restaurants)
        self.assertNotIn('"description"',rows.model_dump_json())

    def test_hinglish_order_and_confirmation(self):
        reply=self.chat("300 ke andar kuch teekha mangao, 30 minute mein, moongfali nahi, main veg hoon")
        self.assertTrue(reply.confirmation_required,reply.text)
        self.assertLessEqual(reply.cart.total,300)
        self.assertLessEqual(reply.cart.eta_minutes,30)
        self.assertIsNone(reply.order)
        self.assertTrue(all("peanut" not in line.dish.allergens for line in reply.cart.items))
        confirmed=self.chat("haan kar do",reply)
        self.assertEqual(confirmed.order.status,"PLACED")
        track=self.chat("mera order ka status batao",confirmed)
        self.assertEqual(track.order.order_id,confirmed.order.order_id)

    def test_provider_diagnostic_is_exposed_without_secret_and_fallback_safe(self):
        from urllib.error import HTTPError
        from backend.llm_planner import CompatiblePlanner
        def fail(_):
            raise HTTPError("https://api.groq.com",401,"synthetic private details",None,None)
        self.agent.planner=CompatiblePlanner(self.agent.planner,"https://api.groq.com/openai/v1",
            "openai/gpt-oss-20b","fake-local-test-key",fail)
        reply=self.chat("order something spicy under 300")
        self.assertEqual(reply.mode,"deterministic")
        self.assertEqual(reply.planner_status,"provider_http_401")
        self.assertTrue(reply.confirmation_required)
        self.assertIsNone(reply.order)
        self.assertNotIn("synthetic private details",reply.model_dump_json())
        self.assertNotIn("fake-local-test-key",reply.model_dump_json())

    def test_existing_order_tracking_followups_are_read_only_without_llm(self):
        placed=self.chat("yes",self.chat("order something spicy under 300"))
        oid=placed.order.order_id
        from backend.llm_planner import CompatiblePlanner
        def forbidden(_):
            self.fail("Order tracking must not use a provider.")
        self.agent.planner=CompatiblePlanner(self.agent.planner,"https://api.groq.com/openai/v1",
            "openai/gpt-oss-20b","fake-local-test-key",forbidden)
        # Fresh conversation: a sole existing order can be selected safely.
        first=self.chat("hello in how much time I Wonder What You Did deliver to me")
        for reply in (first,self.chat(oid.lower(),first),self.chat("I already ordered pani puri and already provided you its order id",first)):
            self.assertEqual(reply.order.order_id,oid)
            self.assertEqual(reply.provider_usage.attempts,0)
            self.assertFalse(reply.cart.items)
            self.assertFalse(reply.confirmation_required)
            self.assertNotIn("place_order",[x.name for x in reply.trace])
        self.assertEqual(len(self.facade.list_orders(self.user).orders),1)

    def test_tracking_id_never_changes_cart_or_crosses_accounts(self):
        placed=self.chat("yes",self.chat("order something spicy under 300"))
        oid=placed.order.order_id
        pending=self.chat("order something spicy under 300")
        self.assertTrue(pending.confirmation_required)
        lookup=self.chat(oid,pending)
        self.assertEqual(lookup.order.order_id,oid)
        self.assertEqual(lookup.cart,pending.cart)
        self.assertFalse(lookup.confirmation_required)
        self.assertIsNone(self.chat("yes",lookup).order)
        stranger=self.account(diet="veg",budget=500)
        denied=self.chat(oid,user=stranger)
        self.assertIsNone(denied.order)
        self.assertFalse(denied.cart.items)
        self.assertIn("Order not found",denied.text)
        self.assertEqual(denied.provider_usage.attempts,0)
        self.assertFalse(self.facade.list_orders(stranger).orders)

    def test_tracking_with_multiple_orders_asks_for_id(self):
        a=self.chat("yes",self.chat("order something spicy under 300"))
        b=self.chat("yes",self.chat("order something spicy under 300"))
        self.assertNotEqual(a.order.order_id,b.order.order_id)
        prompt=self.chat("When will my order arrive?")
        self.assertIn("Which order ID",prompt.text)
        self.assertIsNone(prompt.order)
        answer=self.chat(a.order.order_id,prompt)
        self.assertEqual(answer.order.order_id,a.order.order_id)
        corrected=self.chat("I already ordered pani puri",answer)
        self.assertEqual(corrected.order.order_id,a.order.order_id)
        self.assertFalse(corrected.cart.items)
        multiple=self.chat(a.order.order_id+" "+b.order.order_id,answer)
        self.assertIn("one order ID",multiple.text)
        self.assertIsNone(multiple.order)
        negative=self.chat("don't cancel order "+a.order.order_id,answer)
        self.assertNotEqual(negative.order.status,"CANCELLED")

    def test_tracking_no_orders_or_malformed_id_is_safe(self):
        for message in ("When will my order arrive?","O-123abcd"):
            reply=self.chat(message)
            self.assertIsNone(reply.order)
            self.assertFalse(reply.cart.items)
            self.assertFalse(reply.confirmation_required)
            self.assertEqual(reply.provider_usage.attempts,0)

    def test_qa_hinglish_named_swap_is_atomic_and_requires_new_preview(self):
        user=self.account(diet="veg",allergens=["peanut"],budget=2000)
        first=self.chat("order paneer",user=user)
        self.assertIn("paneer",first.cart.items[0].dish.name.lower())
        swap=self.chat("Paneer ki jagah dosa kar do",first,user)
        self.assertEqual(len(swap.cart.items),1)
        self.assertIn("dosa",swap.cart.items[0].dish.name.lower())
        self.assertEqual(swap.cart.items[0].quantity,1)
        self.assertTrue(swap.confirmation_required)
        self.assertIsNone(swap.order)
        self.assertNotIn("peanut",swap.cart.items[0].dish.allergens)
        self.assertFalse(self.facade.list_orders(user).orders)

    def test_qa_mild_edit_replaces_instead_of_adding(self):
        user=self.account(diet="veg",budget=2000)
        first=self.chat("order spicy dosa",user=user)
        self.assertIn("dosa",first.cart.items[0].dish.name.lower())
        swapped=self.chat("Actually, make it less spicy",first,user)
        self.assertEqual(len(swapped.cart.items),1)
        self.assertLess(swapped.cart.items[0].dish.spice_level,first.cart.items[0].dish.spice_level)
        self.assertTrue(swapped.confirmation_required)
        self.assertIsNone(swapped.order)

    def test_qa_browse_followups_never_add_food(self):
        user=self.account(diet="veg",budget=2000)
        first=self.chat("Suggest pizza",user=user)
        chinese=self.chat("Actually Chinese",first,user)
        self.assertTrue(chinese.suggestions)
        budget=self.chat("Under 250",chinese,user)
        self.assertTrue(budget.suggestions)
        for reply in (first,chinese,budget):
            self.assertFalse(reply.cart.items)
            self.assertIsNone(reply.order)
        self.assertTrue(all(x.price<=250 for x in budget.suggestions))
        a=self.chat("Suggest food under 200",user=user)
        b=self.chat("Something from South India",a,user)
        self.assertFalse(b.cart.items)
        self.assertTrue(all(x.price<=200 for x in b.suggestions))

    def test_qa_ambiguous_suggestion_preserves_choices(self):
        first=self.chat("Suggest something for dinner")
        choice=first.suggestions[0]
        unclear=self.chat("That one",first)
        self.assertFalse(unclear.cart.items)
        self.assertEqual(first.suggestions,unclear.suggestions)
        selected=self.chat("Actually the first one",unclear)
        self.assertEqual(selected.cart.items[0].dish.id,choice.dish_id)
        self.assertTrue(selected.confirmation_required)
        self.assertIsNone(selected.order)

    def test_qa_relative_quantity_and_total(self):
        user=self.account(diet="veg",budget=2000)
        a=self.chat("Order dosa",user=user)
        b=self.chat("Add two more",a,user)
        c=self.chat("Remove one",b,user)
        d=self.chat("How much is the total?",c,user)
        self.assertEqual([x.cart.items[0].quantity for x in (a,b,c,d)],[1,3,2,2])
        self.assertEqual(c.cart,d.cart)
        self.assertIn(str(c.cart.total),d.text)
        self.assertIsNone(d.order)
        self.assertTrue(all(x.cart.items[0].dish.id==a.cart.items[0].dish.id for x in (b,c,d)))

    def test_qa_tracking_colloquial_and_hinglish_without_provider(self):
        placed=self.chat("yes",self.chat("order something spicy under 300"))
        for message in ("Where is my food?","How much time will it take?","Mera khana kab tak aayega?","Maine pehle hi order kar diya hai"):
            reply=self.chat(message)
            self.assertEqual(reply.order.order_id,placed.order.order_id)
            self.assertFalse(reply.cart.items)
            self.assertEqual(reply.provider_usage.attempts,0)

    def test_qa_provider_cannot_turn_browsing_into_cart_add(self):
        import json
        from backend.llm_planner import CompatiblePlanner
        calls=[]
        def fake(_):
            calls.append(1)
            return {"choices":[{"message":{"content":json.dumps({"action":"order","query":"dosa"})}}]}
        self.agent.planner=CompatiblePlanner(self.agent.planner,"https://example.invalid/v1","test-model","fake-local-test-key",fake)
        a=self.chat("Suggest dosa")
        self.assertFalse(a.cart.items)
        self.assertTrue(a.suggestions)
        b=self.chat("Actually Chinese",a)
        self.assertFalse(b.cart.items)
        self.assertEqual(b.provider_usage.attempts,0)
        self.assertEqual(len(calls),1)

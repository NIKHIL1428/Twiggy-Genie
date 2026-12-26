from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

from backend.cart import AddItem, CartError, CartService, Requirements, SetQuantity, SwapItem
from backend.cart_repository import CartRepository
from backend.catalogue import Catalogue
from backend.models import Profile
from backend.store import Store

class CartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue.load()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "test.sqlite3")
        self.service = CartService(CartRepository(self.store), self.catalogue)
        self.user = self.account()
        self.other = self.account()
        self.dish = self.catalogue.dishes["D0001"]

    def account(self, **changes):
        p = Profile(**({"diet": "nonveg", "city": "Bengaluru"} | changes))
        return self.store.authenticate(self.store.create_user(p)).id

    def assert_error(self, code, fn):
        with self.assertRaises(CartError) as raised:
            fn()
        self.assertEqual(raised.exception.code, code)

    def test_add_update_remove_totals_and_isolation(self):
        a = self.service.add(self.user, AddItem(dish_id=self.dish.id, quantity=2))
        self.assertEqual(a.total, self.dish.price * 2)
        self.assertEqual(a.revision, 1)
        b = self.service.add(self.user, AddItem(dish_id=self.dish.id))
        self.assertEqual(b.items[0].quantity, 3)
        self.assertEqual(self.service.view(self.other).total, 0)
        c = self.service.set_quantity(self.user, self.dish.id, SetQuantity(quantity=1))
        self.assertEqual(c.total, self.dish.price)
        d = self.service.remove(self.user, self.dish.id)
        self.assertEqual(d.total, 0)
        self.assertEqual(d.revision, 4)
        self.assertFalse(d.checkout_ready)

    def test_profile_budget_and_tightened_request_budget(self):
        user = self.account(budget=400)
        self.service.add(user, AddItem(dish_id=self.dish.id, requirements=Requirements(max_total=350)))
        self.assert_error("budget_exceeded", lambda: self.service.add(user, AddItem(dish_id=self.dish.id,
            requirements=Requirements(max_total=2000))))
        self.assertEqual(self.service.view(user).effective_budget, 350)
        self.assertEqual(self.service.view(user).total, self.dish.price)

    def test_explicit_allergen_and_diet_saved(self):
        user = self.account()
        safe = next(d for d in self.catalogue.menu("R001") if d.veg_type=="veg" and not d.allergens)
        bad = next(d for d in self.catalogue.menu("R001") if "gluten" in d.allergens)
        self.service.add(user, AddItem(dish_id=safe.id, requirements=Requirements(diet="veg", exclude_allergens=["gluten"])))
        with self.assertRaises(CartError):
            self.service.add(user, AddItem(dish_id=bad.id))
        self.assertEqual(len(self.service.view(user).items), 1)

    def test_diet_and_allergens_block_direct_add(self):
        veg = self.account(diet="veg")
        nonveg = next(d for d in self.catalogue.menu("R001") if d.veg_type=="nonveg")
        self.assert_error("diet_violation", lambda: self.service.add(veg, AddItem(dish_id=nonveg.id)))
        gluten = next(d for d in self.catalogue.menu("R001") if "gluten" in d.allergens)
        allergic = self.account(allergens=["gluten"])
        self.assert_error("allergen_violation", lambda: self.service.add(allergic, AddItem(dish_id=gluten.id)))
        unknown = self.account(allergens=["unknown"])
        self.assert_error("allergen_violation", lambda: self.service.add(unknown, AddItem(dish_id=self.dish.id)))

    def test_closed_wrong_city_and_multi_restaurant(self):
        closed = self.catalogue.menu("R013")[0]
        self.assert_error("restaurant_closed", lambda: self.service.add(self.user, AddItem(dish_id=closed.id)))
        wrong_city = self.catalogue.menu("R002")[0]
        self.assert_error("city_mismatch", lambda: self.service.add(self.user, AddItem(dish_id=wrong_city.id)))
        self.service.add(self.user, AddItem(dish_id=self.dish.id))
        other_restaurant = next(r for r in self.catalogue.restaurants.values() if r.id!="R001" and r.city=="Bengaluru" and r.is_open)
        self.assert_error("multiple_restaurants", lambda: self.service.add(self.user, AddItem(dish_id=self.catalogue.menu(other_restaurant.id)[0].id)))

    def test_high_value_flag_and_quantity_bounds(self):
        a = self.service.add(self.user, AddItem(dish_id=self.dish.id, quantity=10))
        self.assertTrue(a.requires_extra_confirmation)
        self.assert_error("invalid_quantity", lambda: self.service.add(self.user, AddItem(dish_id=self.dish.id, quantity=100)))
        self.assertEqual(self.service.view(self.user).items[0].quantity, 10)

    def test_atomic_swap_and_current_profile_revalidation(self):
        self.service.add(self.user, AddItem(dish_id=self.dish.id, quantity=2))
        replacement = self.catalogue.menu("R001")[1]
        result = self.service.swap(self.user, SwapItem(from_dish_id=self.dish.id,to_dish_id=replacement.id))
        self.assertEqual([(i.dish.id,i.quantity) for i in result.items], [(replacement.id,2)])
        self.store.update_profile(self.user, Profile(diet="nonveg",city="Mumbai"))
        self.assertFalse(self.service.view(self.user).checkout_ready)
        self.assert_error("city_mismatch", lambda: self.service.set_quantity(self.user, replacement.id, SetQuantity(quantity=3)))
        self.assertEqual(self.service.set_quantity(self.user,replacement.id,SetQuantity(quantity=1)).items[0].quantity, 1)
        self.assertEqual(self.service.clear(self.user).items, [])

    def test_eta_cap_and_reset(self):
        self.assert_error("eta_exceeded", lambda: self.service.add(self.user, AddItem(dish_id=self.dish.id,
            requirements=Requirements(max_eta_minutes=1))))
        self.service.add(self.user, AddItem(dish_id=self.dish.id, requirements=Requirements(max_total=350)))
        self.service.clear(self.user)
        self.assertIsNone(self.service.view(self.user).limits.max_total)
        self.assertTrue(self.service.add(self.user, AddItem(dish_id=self.dish.id,quantity=2)).checkout_ready)

    def test_parallel_adds_do_not_lose_updates(self):
        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(lambda _: self.service.add(self.user, AddItem(dish_id=self.dish.id)), range(8)))
        cart = self.service.view(self.user)
        self.assertEqual(cart.items[0].quantity,8)
        self.assertEqual(cart.total,self.dish.price*8)
        self.assertEqual(cart.revision,8)

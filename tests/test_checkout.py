import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from backend.cart import AddItem, CartError, CartService, SetQuantity
from backend.cart_repository import CartRepository
from backend.catalogue import Catalogue
from backend.checkout import CheckoutService, CONFIRMATION_TTL_SECONDS
from backend.models import Profile
from backend.order_repository import OrderRepository
from backend.store import Store, token_digest

class CheckoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue.load()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/"test.sqlite3")
        self.repo = OrderRepository(self.store)
        self.cart = CartService(CartRepository(self.store),self.catalogue)
        self.now = 1000
        self.checkout = CheckoutService(self.cart,self.repo,lambda:self.now)
        self.user = self.account()
        self.other = self.account()

    def account(self, **changes):
        p = Profile(**({"diet":"veg","city":"Bengaluru"}|changes))
        return self.store.authenticate(self.store.create_user(p)).id

    def add(self, quantity=1):
        return self.cart.add(self.user,AddItem(dish_id="D0001",quantity=quantity))

    def assert_error(self,code,fn):
        with self.assertRaises(CartError) as raised:
            fn()
        self.assertEqual(raised.exception.code,code)

    def test_valid_confirmation_required_and_single_use(self):
        self.assert_error("empty_cart",lambda:self.checkout.preview(self.user))
        self.add()
        self.assert_error("invalid_confirmation",lambda:self.checkout.place(self.user,"invalid"))
        preview = self.checkout.preview(self.user)
        self.assert_error("invalid_confirmation",lambda:self.checkout.place(self.other,preview.confirmation_id))
        with self.store.connection() as db:
            row = self.repo.get_confirmation(db,self.user,token_digest(preview.confirmation_id))
            self.assertEqual(row.expires_at,self.now+CONFIRMATION_TTL_SECONDS)
        result = self.checkout.place(self.user,preview.confirmation_id)
        self.assertEqual(result.status,"PLACED")
        self.assertEqual(result.order.snapshot.cart.total,343)
        self.assertEqual(self.cart.view(self.user).items,[])
        self.assert_error("invalid_confirmation",lambda:self.checkout.place(self.user,preview.confirmation_id))
        with self.store.connection() as db:
            self.assertEqual(len(self.repo.list_orders(db,self.user,10)),1)

    def test_expiry_and_preview_rotation(self):
        self.add()
        a = self.checkout.preview(self.user)
        b = self.checkout.preview(self.user)
        self.assert_error("invalid_confirmation",lambda:self.checkout.place(self.user,a.confirmation_id))
        self.now = b.expires_at
        self.assert_error("confirmation_expired",lambda:self.checkout.place(self.user,b.confirmation_id))
        self.assertEqual(self.cart.view(self.user).total,343)

    def test_cart_and_profile_change_invalidate_confirmation(self):
        self.add()
        a = self.checkout.preview(self.user)
        self.cart.set_quantity(self.user,"D0001",SetQuantity(quantity=2))
        self.assert_error("stale_confirmation",lambda:self.checkout.place(self.user,a.confirmation_id))
        b = self.checkout.preview(self.user)
        self.store.update_profile(self.user,Profile(diet="veg",city="Bengaluru",address="Changed address"))
        self.assert_error("stale_confirmation",lambda:self.checkout.place(self.user,b.confirmation_id))
        c = self.checkout.preview(self.user)
        self.store.update_profile(self.user,Profile(diet="jain",city="Bengaluru"))
        self.assert_error("diet_violation",lambda:self.checkout.place(self.user,c.confirmation_id))

    def test_high_value_requires_second_confirmation(self):
        self.add(10)
        first = self.checkout.preview(self.user)
        self.assertTrue(first.requires_extra_confirmation)
        challenge = self.checkout.place(self.user,first.confirmation_id)
        self.assertEqual(challenge.status,"ADDITIONAL_CONFIRMATION_REQUIRED")
        self.assertNotEqual(challenge.confirmation_id,first.confirmation_id)
        self.assertEqual(challenge.expires_at,first.expires_at)
        self.assertIsNone(challenge.order_id)
        with self.store.connection() as db:
            self.assertEqual(self.repo.list_orders(db,self.user,10),[])
        self.assert_error("invalid_confirmation",lambda:self.checkout.place(self.user,first.confirmation_id))
        result = self.checkout.place(self.user,challenge.confirmation_id)
        self.assertEqual(result.order.snapshot.cart.total,3430)

    def test_high_value_second_confirmation_invalidated_by_edit(self):
        self.add(10)
        first = self.checkout.preview(self.user)
        second = self.checkout.place(self.user,first.confirmation_id)
        self.cart.set_quantity(self.user,"D0001",SetQuantity(quantity=9))
        self.assert_error("stale_confirmation",lambda:self.checkout.place(self.user,second.confirmation_id))

    def test_concurrent_place_creates_exactly_one_order(self):
        self.add()
        preview = self.checkout.preview(self.user)
        def attempt(_):
            try:
                return self.checkout.place(self.user,preview.confirmation_id).status
            except CartError as e:
                return e.code
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(attempt,range(8)))
        self.assertEqual(results.count("PLACED"),1)
        self.assertEqual(results.count("invalid_confirmation"),7)
        with self.store.connection() as db:
            self.assertEqual(len(self.repo.list_orders(db,self.user,10)),1)

    def test_budget_revalidated_at_placement(self):
        self.add(2)
        preview = self.checkout.preview(self.user)
        self.store.update_profile(self.user, Profile(diet="veg",city="Bengaluru",budget=500))
        self.assert_error("budget_exceeded",lambda:self.checkout.place(self.user,preview.confirmation_id))

    def test_transaction_failure_restores_cart_and_confirmation(self):
        self.add()
        preview = self.checkout.preview(self.user)
        original = self.repo.create_order
        def fail(*args):
            raise RuntimeError("simulated storage failure")
        self.repo.create_order = fail
        with self.assertRaises(RuntimeError):
            self.checkout.place(self.user,preview.confirmation_id)
        self.repo.create_order = original
        self.assertEqual(self.cart.view(self.user).total,343)
        self.assertEqual(self.checkout.place(self.user,preview.confirmation_id).status,"PLACED")

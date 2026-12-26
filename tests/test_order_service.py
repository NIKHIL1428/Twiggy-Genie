import tempfile
import unittest
from pathlib import Path
from backend.cart import AddItem, CartError, CartService
from backend.cart_repository import CartRepository
from backend.catalogue import Catalogue
from backend.checkout import CheckoutService
from backend.models import Profile
from backend.order_repository import OrderRepository
from backend.order_service import OrderService, simulated_status
from backend.store import Store

class OrderServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/"order.sqlite3")
        self.repo=OrderRepository(self.store)
        self.cart=CartService(CartRepository(self.store),Catalogue.load())
        self.now=1000
        self.checkout=CheckoutService(self.cart,self.repo,lambda:self.now)
        self.service=OrderService(self.repo,lambda:self.now)
        p=Profile(diet="veg",city="Bengaluru")
        self.user=self.store.authenticate(self.store.create_user(p)).id
        self.other=self.store.authenticate(self.store.create_user(p)).id
        self.cart.add(self.user,AddItem(dish_id="D0001"))
        self.order_id=self.checkout.place(self.user,self.checkout.preview(self.user).confirmation_id).order_id

    def test_full_lifecycle_and_persistence(self):
        for seconds,status in ((0,"PLACED"),(5,"ACCEPTED"),(15,"PREPARING"),(45,"OUT_FOR_DELIVERY"),(75,"DELIVERED")):
            self.now=1000+seconds
            order=self.service.track(self.user,self.order_id)
            self.assertEqual(order.status,status)
            self.assertEqual(order.updated_at,self.now)
            self.assertEqual(order.snapshot.cart.total,343)
        fresh=OrderService(OrderRepository(Store(self.store.path)),lambda:self.now)
        self.assertEqual(fresh.track(self.user,self.order_id).status,"DELIVERED")

    def test_cancel_preparing_idempotent_and_terminal(self):
        self.now=1015
        order=self.service.cancel(self.user,self.order_id)
        self.assertEqual(order.status,"CANCELLED")
        self.now=1200
        self.assertEqual(self.service.cancel(self.user,self.order_id).updated_at,1015)
        self.assertEqual(self.service.track(self.user,self.order_id).status,"CANCELLED")

    def test_cannot_cancel_after_dispatch(self):
        self.now=1045
        with self.assertRaises(CartError) as e:
            self.service.cancel(self.user,self.order_id)
        self.assertEqual(e.exception.code,"cannot_cancel")
        self.assertEqual(self.service.track(self.user,self.order_id).status,"OUT_FOR_DELIVERY")

    def test_order_isolation(self):
        self.assertEqual(self.service.list(self.other),[])
        for fn in (self.service.track,self.service.cancel):
            with self.assertRaises(CartError) as e:
                fn(self.other,self.order_id)
            self.assertEqual(e.exception.status,404)
        self.assertEqual(self.service.list(self.user)[0].order_id,self.order_id)

    def test_status_never_regresses_with_clock_adjustment(self):
        self.now=1045
        self.assertEqual(self.service.track(self.user,self.order_id).status,"OUT_FOR_DELIVERY")
        self.now=1000
        self.assertEqual(self.service.track(self.user,self.order_id).status,"OUT_FOR_DELIVERY")

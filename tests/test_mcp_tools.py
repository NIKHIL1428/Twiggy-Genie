import tempfile
import unittest
from pathlib import Path
from backend.cart import CartError,CartService
from backend.cart_repository import CartRepository
from backend.catalogue import Catalogue
from backend.checkout import CheckoutService
from backend.mcp_auth import McpBearerGate
from backend.mcp_tools import REQUIRED_TOOLS,OPTIONAL_TOOLS,ToolFacade,ToolAddInput
from backend.models import Profile
from backend.order_repository import OrderRepository
from backend.order_service import OrderService
from backend.search import CatalogueService,SearchFilters
from backend.store import Store

class ToolFacadeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue=Catalogue.load()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/"test.sqlite3")
        cart=CartService(CartRepository(self.store),self.catalogue)
        repo=OrderRepository(self.store)
        self.facade=ToolFacade(self.store,CatalogueService(self.catalogue),cart,CheckoutService(cart,repo),OrderService(repo))
        profile=Profile(diet="veg",city="Bengaluru",budget=500)
        self.token=self.store.create_user(profile)
        self.user=self.facade.authenticate("Bearer "+self.token)
        self.other=self.facade.authenticate("Bearer "+self.store.create_user(profile))

    def test_exact_required_tools_and_end_to_end(self):
        for name in REQUIRED_TOOLS+OPTIONAL_TOOLS:
            self.assertTrue(callable(getattr(self.facade,name)))
        rows=self.facade.search_restaurants(self.user,SearchFilters()).restaurants
        self.assertTrue(rows)
        self.assertTrue(self.facade.get_menu(self.user,"R001").items)
        cart=self.facade.add_to_cart(self.user,ToolAddInput(dish_id="D0001",restaurant_id="R001"))
        self.assertEqual(cart.total,343)
        self.assertEqual(self.facade.view_cart(self.other).total,0)
        preview=self.facade.preview_order(self.user)
        order=self.facade.place_order(self.user,preview.confirmation_id)
        self.assertEqual(order.status,"PLACED")
        self.assertEqual(self.facade.track_order(self.user,order.order_id).order_id,order.order_id)
        self.assertEqual(self.facade.cancel_order(self.user,order.order_id).status,"CANCELLED")

    def test_bad_token_and_mismatched_restaurant(self):
        for auth in (None,"Basic abc","Bearer wrong","Bearer "+self.token+" extra"):
            with self.assertRaises(CartError):
                self.facade.authenticate(auth)
        with self.assertRaises(CartError):
            self.facade.add_to_cart(self.user,ToolAddInput(dish_id="D0001",restaurant_id="R002"))
        self.assertEqual(self.facade.view_cart(self.user).items,[])

    def test_http_gate_bearer_origin_host_and_revocation(self):
        gate=McpBearerGate(None,self.store)
        headers=[(b"host",b"localhost:8000"),(b"authorization",("Bearer "+self.token).encode())]
        self.assertIsNone(gate.authorized(headers))
        self.assertEqual(gate.authorized(headers[:1])[0],401)
        self.assertEqual(gate.authorized(headers+[(b"authorization",b"Bearer different")])[0],401)
        self.assertEqual(gate.authorized(headers+[(b"origin",b"https://evil.example")])[0],403)
        self.assertEqual(gate.authorized([(b"host",b"evil.example"),headers[1]])[0],403)
        self.store.revoke(self.token)
        self.assertEqual(gate.authorized(headers)[0],401)

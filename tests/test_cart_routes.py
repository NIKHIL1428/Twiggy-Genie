"""Socket-free cart route wiring tests; HTTP end-to-end tests need a local network."""
import os
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from pydantic import ValidationError
from backend.cart import AddItem, SetQuantity
from backend.models import Profile

class CartRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        os.environ.setdefault("TWIGGY_DB", str(Path(self.temp.name) / "import.sqlite3"))
        from backend.main import create_app
        self.app = create_app(Path(self.temp.name) / "test.sqlite3")
        store = self.app.state.store
        p = Profile(diet="veg",city="Bengaluru",budget=500)
        self.user = store.authenticate(store.create_user(p))
        self.other = store.authenticate(store.create_user(p))
        self.routes = {(r.path, method):r.endpoint for r in self.app.routes
                       if hasattr(r,"endpoint") for method in getattr(r,"methods",[])}

    def test_routes_require_bearer_and_isolate_cart(self):
        paths = self.app.openapi()["paths"]
        for path in ("/api/cart", "/api/cart/items", "/api/cart/items/{dish_id}", "/api/cart/swap"):
            for operation in paths[path].values():
                self.assertIn("authorization",[p["name"] for p in operation.get("parameters",[])])
        a = self.routes[("/api/cart/items","POST")](AddItem(dish_id="D0001"),self.user)
        self.assertEqual(a.total,343)
        self.assertEqual(self.routes[("/api/cart","GET")](self.other).total,0)
        with self.assertRaises(HTTPException) as error:
            self.routes[("/api/cart/items/{dish_id}","PATCH")]("D0001", SetQuantity(quantity=2),self.user)
        self.assertEqual(error.exception.status_code,409)
        self.assertEqual(error.exception.detail["code"],"budget_exceeded")
        self.assertEqual(self.routes[("/api/cart","DELETE")](self.user).total,0)

    def test_request_validation_rejects_injected_price_or_owner(self):
        for payload in ({"dish_id":"D0001","quantity":0}, {"dish_id":"D0001","quantity":1.5},
                        {"dish_id":"D0001","price":1}, {"dish_id":"D0001","user_id":"someone-else"}):
            with self.assertRaises(ValidationError):
                AddItem.model_validate(payload)

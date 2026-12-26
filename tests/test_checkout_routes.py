import os
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from pydantic import ValidationError
from backend.cart import AddItem
from backend.models import Profile
from backend.order_models import PlaceOrderRequest

class CheckoutRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        os.environ.setdefault("TWIGGY_DB",str(Path(self.temp.name)/"import.sqlite3"))
        from backend.main import create_app
        self.app=create_app(Path(self.temp.name)/"test.sqlite3")
        store=self.app.state.store
        p=Profile(diet="veg",city="Bengaluru")
        self.user=store.authenticate(store.create_user(p))
        self.other=store.authenticate(store.create_user(p))
        self.routes={(r.path,m):r.endpoint for r in self.app.routes if hasattr(r,"endpoint") for m in getattr(r,"methods",[])}

    def test_order_routes_and_owner_isolation(self):
        paths=self.app.openapi()["paths"]
        for path in ("/api/orders/preview","/api/orders/place","/api/orders","/api/orders/{order_id}","/api/orders/{order_id}/cancel"):
            for operation in paths[path].values():
                self.assertIn("authorization",[p["name"] for p in operation.get("parameters",[])])
        self.routes[("/api/cart/items","POST")](AddItem(dish_id="D0001"),self.user)
        preview=self.routes[("/api/orders/preview","POST")](self.user)
        request=PlaceOrderRequest(confirmation_id=preview.confirmation_id)
        result=self.routes[("/api/orders/place","POST")](request,self.user)
        self.assertEqual(result.status,"PLACED")
        self.assertEqual(self.routes[("/api/orders/{order_id}","GET")](result.order_id,self.user).order_id,result.order_id)
        with self.assertRaises(HTTPException) as error:
            self.routes[("/api/orders/{order_id}","GET")](result.order_id,self.other)
        self.assertEqual(error.exception.status_code,404)
        cancelled=self.routes[("/api/orders/{order_id}/cancel","POST")](result.order_id,self.user)
        self.assertEqual(cancelled.status,"CANCELLED")
        self.assertEqual(self.routes[("/api/orders","GET")](20,self.other),[])

    def test_place_request_cannot_accept_user_or_price_override(self):
        for payload in ({},{"confirmation_id":"short"},{"confirmation_id":"x"*32,"user_id":"other"},
                        {"confirmation_id":"x"*32,"total":1}):
            with self.assertRaises(ValidationError):
                PlaceOrderRequest.model_validate(payload)

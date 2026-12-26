"""Socket-free route wiring and schema checks."""
import os
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException

from backend.models import Account, Profile
from backend.search import SearchFilters

class RouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # The module-level app may create a DB on import; keep it out of the repo.
        os.environ.setdefault("TWIGGY_DB", str(Path(self.temp.name) / "import.sqlite3"))
        from backend.main import create_app
        self.app = create_app(Path(self.temp.name) / "test.sqlite3")
        self.user = Account(id="test", email=None, profile=Profile(diet="veg", city="Bengaluru", budget=300))

    def test_catalogue_routes_and_injected_user(self):
        paths = self.app.openapi()["paths"]
        for path, method in (("/api/restaurants/search", "post"), ("/api/restaurants/{restaurant_id}/menu", "get")):
            operation = paths[path][method]
            self.assertIn("authorization", [p["name"] for p in operation.get("parameters", [])])
        routes = {r.path: r.endpoint for r in self.app.routes if hasattr(r, "endpoint")}
        rows = routes["/api/restaurants/search"](SearchFilters(), self.user)
        self.assertTrue(rows)
        self.assertTrue(all(r.restaurant.city == "Bengaluru" for r in rows))
        menu = routes["/api/restaurants/{restaurant_id}/menu"]("R001", self.user)
        self.assertEqual(menu.restaurant.id, "R001")
        with self.assertRaises(HTTPException) as error:
            routes["/api/restaurants/{restaurant_id}/menu"]("R002", self.user)
        self.assertEqual(error.exception.status_code, 404)

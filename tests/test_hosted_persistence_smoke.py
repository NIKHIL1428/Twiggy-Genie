"""Run the interactive persistence checker against a real SQLite app recreation."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import hosted_persistence_smoke as smoke


class HostedPersistenceSmokeTests(unittest.TestCase):
    def test_before_after_recreating_app_on_same_database(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "TWIGGY_DB": str(Path(tmp) / "import.sqlite3"), "LLM_API_KEY": "", "LLM_BASE_URL": "", "LLM_MODEL": ""
        }):
            from backend.main import create_app
            from backend.models import Signup, Login
            from backend.search import SearchFilters
            from backend.cart import AddItem
            from backend.agent_models import ChatRequest
            database = Path(tmp) / "persistent.sqlite3"
            app = create_app(database)

            def request(client, path, method="GET", body=None, token=None, expected=200):
                # Resolve the actual route functions and authenticate against the recreated store.
                user = app.state.store.authenticate(token) if token else None
                if token:
                    self.assertIsNotNone(user)
                route_path = path
                args = {}
                if path.startswith("/api/genie/conversations/"):
                    route_path = "/api/genie/conversations/{conversation_id}"
                    args = {"conversation_id": path.rsplit("/", 1)[1], "user": user}
                elif path == "/api/auth/signup":
                    args = {"request": Signup.model_validate(body)}
                elif path == "/api/auth/login":
                    args = {"request": Login.model_validate(body)}
                elif path == "/api/restaurants/search":
                    args = {"filters": SearchFilters.model_validate(body), "user": user}
                elif path == "/api/cart/items":
                    args = {"request": AddItem.model_validate(body), "user": user}
                elif path == "/api/genie/chat":
                    args = {"request": ChatRequest.model_validate(body), "user": user}
                elif path == "/api/auth/logout":
                    args = {"token": token, "user": user}
                elif token:
                    args = {"user": user}
                route = next(r for r in app.routes if r.path == route_path and method in getattr(r, "methods", set()))
                self.assertEqual(route.status_code or 200, expected)
                result = route.endpoint(**args)
                def serialize(value):
                    return value.model_dump(mode="json") if hasattr(value, "model_dump") else value
                if result is None:
                    return b""
                return json.dumps([serialize(v) for v in result] if isinstance(result, list) else serialize(result)).encode()

            def recreate(_):
                nonlocal app
                app = create_app(database)

            output = io.StringIO()
            with patch.object(smoke.Client, "request", request), contextlib.redirect_stdout(output):
                smoke.run("http://localhost:8000", pause=recreate)
            self.assertIn("PASS: all five persistence checks", output.getvalue())

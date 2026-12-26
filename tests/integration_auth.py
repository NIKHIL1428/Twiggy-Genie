"""HTTP contract tests using real ASGI requests without third-party test clients."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

# Avoid creating the normal application database when importing the app module.
_TEMP = tempfile.TemporaryDirectory()
os.environ["TWIGGY_DB"] = str(Path(_TEMP.name) / "import.sqlite3")
from backend.main import create_app

PROFILE = {"diet": "veg", "allergens": ["Peanut", "peanut"], "city": "Delhi", "budget": 500}

async def call(app, method, path, payload=None, token=None):
    body = json.dumps(payload).encode() if payload is not None else b""
    headers = [(b"content-type", b"application/json")]
    if token:
        headers.append((b"authorization", ("Bearer " + token).encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
             "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1),
             "server": ("localhost", 80), "root_path": ""}
    messages = []
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    async def send(message):
        messages.append(message)
    await app(scope, receive, send)
    raw = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return messages[0]["status"], json.loads(raw) if raw else None

class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.app = create_app(self.path)

    def request(self, method, path, payload=None, token=None):
        return asyncio.run(call(self.app, method, path, payload, token))

    def eval_token(self, profile=PROFILE):
        status, body = self.request("POST", "/api/eval/token", profile)
        self.assertEqual(status, 200)
        return body["token"]

    def test_eval_tokens_are_unique_and_users_isolated(self):
        a, b = self.eval_token(), self.eval_token()
        self.assertNotEqual(a, b)
        _, first = self.request("GET", "/api/profile", token=a)
        _, second = self.request("GET", "/api/profile", token=b)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["profile"]["allergens"], ["peanut"])
        self.assertIsNotNone(first["profile"]["lat"])
        status, _ = self.request("PUT", "/api/profile", {**PROFILE, "budget": 900}, a)
        self.assertEqual(status, 200)
        _, second = self.request("GET", "/api/profile", token=b)
        self.assertEqual(second["profile"]["budget"], 500)

    def test_signup_login_duplicate_and_wrong_password(self):
        signup = {"email": "test@example.com", "password": "test-pass-123", "profile": PROFILE}
        status, created = self.request("POST", "/api/auth/signup", signup)
        self.assertEqual(status, 201)
        self.assertEqual(self.request("POST", "/api/auth/signup", signup)[0], 409)
        self.assertEqual(self.request("POST", "/api/auth/login", {"email": signup["email"], "password": "wrong"})[0], 401)
        status, logged = self.request("POST", "/api/auth/login", {"email": "TEST@example.com", "password": signup["password"]})
        self.assertEqual(status, 200)
        self.assertNotEqual(created["token"], logged["token"])
        _, a = self.request("GET", "/api/profile", token=created["token"])
        _, b = self.request("GET", "/api/profile", token=logged["token"])
        self.assertEqual(a["id"], b["id"])

    def test_invalid_tokens_and_logout(self):
        self.assertEqual(self.request("GET", "/api/profile")[0], 401)
        self.assertEqual(self.request("GET", "/api/profile", token="bogus")[0], 401)
        t = self.eval_token()
        self.assertEqual(self.request("POST", "/api/auth/logout", token=t)[0], 204)
        self.assertEqual(self.request("GET", "/api/profile", token=t)[0], 401)

    def test_profile_validation(self):
        for change in ({"diet": "unknown"}, {"budget": 0}, {"city": "Unknown"}, {"lat": 1}):
            self.assertEqual(self.request("POST", "/api/eval/token", {**PROFILE, **change})[0], 422)

    def test_persistence_and_hashed_tokens(self):
        token = self.eval_token()
        self.app = create_app(self.path)
        self.assertEqual(self.request("GET", "/api/profile", token=token)[0], 200)
        with self.app.state.store.connection() as db:
            digest = db.execute("SELECT digest FROM tokens").fetchone()["digest"]
            self.assertNotEqual(token, digest)
            db.execute("UPDATE tokens SET expires_at = 0")
        self.assertEqual(self.request("GET", "/api/profile", token=token)[0], 401)

    def test_all_evaluation_diets(self):
        for diet in ("veg", "jain", "eggetarian", "nonveg"):
            self.eval_token({**PROFILE, "diet": diet})

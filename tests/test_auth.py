"""Socket-free unit tests for auth persistence and validation."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError
from backend.models import Profile, Signup
from backend.store import Store, token_digest

PROFILE = {"diet": "veg", "allergens": ["Peanut", "peanut"], "city": "Delhi", "budget": 500}

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.store = Store(self.path)
        self.profile = Profile(**PROFILE)

    def test_fresh_users_and_isolation(self):
        ta = self.store.create_user(self.profile)
        tb = self.store.create_user(self.profile)
        a, b = self.store.authenticate(ta), self.store.authenticate(tb)
        self.assertNotEqual(a.id, b.id)
        self.assertNotEqual(ta, tb)
        self.assertEqual(a.profile.allergens, ["peanut"])
        self.assertIsNotNone(a.profile.lat)
        self.store.update_profile(a.id, Profile(**{**PROFILE, "budget": 900}))
        self.assertEqual(self.store.authenticate(tb).profile.budget, 500)
        self.assertEqual(self.store.authenticate(ta).profile.budget, 900)

    def test_login_duplicate_and_wrong_password(self):
        email, password = "test@example.com", "test-pass-123"
        token = self.store.create_user(self.profile, email, password)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.create_user(self.profile, email.upper(), password)
        self.assertIsNone(self.store.login(email, "wrong"))
        self.assertIsNone(self.store.login("missing@example.com", password))
        logged = self.store.login(email.upper(), password)
        self.assertNotEqual(token, logged)
        self.assertEqual(self.store.authenticate(token).id, self.store.authenticate(logged).id)
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            self.assertNotEqual(row["password_hash"], password.encode())

    def test_logout_and_invalid_token(self):
        self.assertIsNone(self.store.authenticate("bogus"))
        token = self.store.create_user(self.profile)
        self.store.revoke(token)
        self.assertIsNone(self.store.authenticate(token))

    def test_persistence_and_expiry(self):
        token = self.store.create_user(self.profile)
        self.assertIsNotNone(Store(self.path).authenticate(token))
        with self.store.connection() as db:
            digest = db.execute("SELECT digest FROM tokens").fetchone()["digest"]
            self.assertEqual(digest, token_digest(token))
            self.assertNotEqual(digest, token)
            db.execute("UPDATE tokens SET expires_at = 0")
        self.assertIsNone(self.store.authenticate(token))

    def test_profile_validation(self):
        for change in ({"diet": "invalid"}, {"budget": 0}, {"city": "Unknown"}):
            with self.assertRaises(ValidationError):
                Profile(**{**PROFILE, **change})
        with self.assertRaises(ValueError):
            Profile(**{**PROFILE, "lat": 1}).with_location()
        with self.assertRaises(ValidationError):
            Signup(email="invalid", password="short", profile=self.profile)

    def test_all_evaluation_diets(self):
        for diet in ("veg", "jain", "eggetarian", "nonveg"):
            token = self.store.create_user(Profile(**{**PROFILE, "diet": diet}))
            self.assertEqual(self.store.authenticate(token).profile.diet, diet)

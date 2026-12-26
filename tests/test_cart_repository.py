import tempfile
import unittest
from pathlib import Path
from backend.cart_repository import CartRepository
from backend.models import Profile
from backend.store import Store

class CartRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "cart.sqlite3")
        self.repo = CartRepository(self.store)
        profile = Profile(diet="veg", city="Delhi")
        self.a = self.store.authenticate(self.store.create_user(profile)).id
        self.b = self.store.authenticate(self.store.create_user(profile)).id

    def test_revision_and_user_isolation(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.repo.load(db, self.a).revision, 0)
            self.repo.save(db, self.a, 0, {"D0001": 2}, {"max_total": 500})
            self.assertEqual(self.repo.load(db, self.b).quantities, {})
            self.assertEqual(self.repo.load(db, self.a).revision, 1)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.repo.save(db, self.a, 1, {}, {})
        with self.store.connection() as db:
            self.assertEqual(self.repo.load(db, self.a).revision, 2)

    def test_rollback_and_stale_revision(self):
        with self.assertRaises(ValueError):
            with self.store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                self.repo.save(db, self.a, 0, {"D0001": 2}, {})
                raise ValueError("rollback")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.repo.load(db, self.a).revision, 0)
            self.repo.save(db, self.a, 0, {"D0002": 1}, {})
            with self.assertRaises(RuntimeError):
                self.repo.save(db, self.a, 0, {}, {})

    def test_record_persists_after_restart(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.repo.save(db, self.a, 0, {"D0001": 3}, {"max_total": 900})
        repo = CartRepository(Store(self.store.path))
        with repo.store.connection() as db:
            self.assertEqual(repo.load(db, self.a).quantities, {"D0001": 3})
            self.assertEqual(repo.load(db, self.a).constraints, {"max_total": 900})

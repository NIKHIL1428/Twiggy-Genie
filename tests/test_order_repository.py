import sqlite3
import tempfile
import unittest
from pathlib import Path
from backend.models import Profile
from backend.order_repository import Confirmation, OrderRepository
from backend.store import Store

class OrderRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/"orders.sqlite3")
        self.repo = OrderRepository(self.store)
        p = Profile(diet="veg",city="Delhi")
        self.a = self.store.authenticate(self.store.create_user(p)).id
        self.b = self.store.authenticate(self.store.create_user(p)).id

    def test_digest_scoped_to_user_and_single_use(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.repo.add_confirmation(db,Confirmation("digest",self.a,1,"fingerprint",1,100))
            self.assertIsNone(self.repo.get_confirmation(db,self.b,"digest"))
            self.repo.consume(db,self.a,"digest")
            self.assertTrue(self.repo.get_confirmation(db,self.a,"digest").used)
            with self.assertRaises(RuntimeError):
                self.repo.consume(db,self.a,"digest")

    def test_order_owner_and_unique_confirmation(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.repo.add_confirmation(db,Confirmation("digest",self.a,1,"fingerprint",1,100))
            self.repo.consume(db,self.a,"digest")
            self.repo.create_order(db,self.a,"order-a","digest","{}",50)
            self.assertIsNone(self.repo.get_order(db,self.b,"order-a"))
            self.assertEqual(self.repo.list_orders(db,self.b,10),[])
            with self.assertRaises(sqlite3.IntegrityError):
                self.repo.create_order(db,self.a,"duplicate","digest","{}",50)

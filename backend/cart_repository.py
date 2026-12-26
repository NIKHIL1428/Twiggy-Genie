"""Transactional cart persistence; every key is scoped to its owner."""
from dataclasses import dataclass
import json
import sqlite3

from .models import Profile
from .store import Store

@dataclass(frozen=True)
class CartRecord:
    revision: int
    quantities: dict[str, int]
    constraints: dict

class CartRepository:
    def __init__(self, store: Store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS carts (
                    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0),
                    constraints TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS cart_items (
                    user_id TEXT NOT NULL REFERENCES carts(user_id) ON DELETE CASCADE,
                    dish_id TEXT NOT NULL,
                    quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 100),
                    PRIMARY KEY(user_id, dish_id)
                );
            """)

    def load(self, db: sqlite3.Connection, user_id: str) -> CartRecord:
        row = db.execute("SELECT revision, constraints FROM carts WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            return CartRecord(0, {}, {})
        items = db.execute("SELECT dish_id, quantity FROM cart_items WHERE user_id=? ORDER BY dish_id",
                           (user_id,)).fetchall()
        return CartRecord(row["revision"], {r["dish_id"]: r["quantity"] for r in items},
                          json.loads(row["constraints"]))

    def profile(self, db: sqlite3.Connection, user_id: str) -> Profile:
        row = db.execute("SELECT profile FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise KeyError("User not found")
        return Profile.model_validate_json(row["profile"])

    def save(self, db: sqlite3.Connection, user_id: str, old_revision: int,
             quantities: dict[str, int], constraints: dict) -> CartRecord:
        # Caller holds BEGIN IMMEDIATE so validation and replacement are atomic.
        if self.load(db, user_id).revision != old_revision:
            raise RuntimeError("Cart revision changed")
        revision = old_revision + 1
        encoded = json.dumps(constraints, sort_keys=True, separators=(",", ":"))
        db.execute("""INSERT INTO carts(user_id, revision, constraints) VALUES(?, ?, ?)
                      ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision,
                      constraints=excluded.constraints""", (user_id, revision, encoded))
        db.execute("DELETE FROM cart_items WHERE user_id=?", (user_id,))
        db.executemany("INSERT INTO cart_items(user_id, dish_id, quantity) VALUES(?, ?, ?)",
                       [(user_id, dish_id, quantity) for dish_id, quantity in quantities.items()])
        return CartRecord(revision, dict(quantities), dict(constraints))

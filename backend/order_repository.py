"""Persistent checkout challenges and order snapshots."""
from dataclasses import dataclass
import sqlite3
from .store import Store

@dataclass(frozen=True)
class Confirmation:
    digest: str
    user_id: str
    cart_revision: int
    fingerprint: str
    stage: int
    expires_at: int
    used: bool = False

class OrderRepository:
    def __init__(self, store: Store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS confirmations (
                    digest TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    cart_revision INTEGER NOT NULL,
                    fingerprint TEXT NOT NULL,
                    stage INTEGER NOT NULL CHECK(stage IN (1,2)),
                    expires_at INTEGER NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1))
                );
                CREATE INDEX IF NOT EXISTS confirmations_owner ON confirmations(user_id);
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    confirmation_digest TEXT NOT NULL UNIQUE REFERENCES confirmations(digest),
                    snapshot TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN (
                        'PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED'
                    )),
                    placed_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS orders_owner ON orders(user_id, placed_at);
            """)

    def add_confirmation(self, db: sqlite3.Connection, row: Confirmation):
        db.execute("""INSERT INTO confirmations
                    (digest,user_id,cart_revision,fingerprint,stage,expires_at,used)
                    VALUES(?,?,?,?,?,?,?)""",
                   (row.digest,row.user_id,row.cart_revision,row.fingerprint,row.stage,row.expires_at,int(row.used)))

    def get_confirmation(self, db: sqlite3.Connection, user_id: str, digest: str) -> Confirmation | None:
        row = db.execute("SELECT * FROM confirmations WHERE user_id=? AND digest=?", (user_id,digest)).fetchone()
        if row is None:
            return None
        return Confirmation(row["digest"],row["user_id"],row["cart_revision"],row["fingerprint"],
                            row["stage"],row["expires_at"],bool(row["used"]))

    def invalidate(self, db: sqlite3.Connection, user_id: str):
        db.execute("UPDATE confirmations SET used=1 WHERE user_id=? AND used=0", (user_id,))

    def consume(self, db: sqlite3.Connection, user_id: str, digest: str):
        updated = db.execute("UPDATE confirmations SET used=1 WHERE user_id=? AND digest=? AND used=0",
                             (user_id,digest))
        if updated.rowcount != 1:
            raise RuntimeError("Confirmation was concurrently consumed")

    def create_order(self, db: sqlite3.Connection, user_id: str, order_id: str,
                     digest: str, snapshot: str, now: int):
        db.execute("""INSERT INTO orders
                    (id,user_id,confirmation_digest,snapshot,status,placed_at,updated_at)
                    VALUES(?,?,?,?,'PLACED',?,?)""", (order_id,user_id,digest,snapshot,now,now))

    def get_order(self, db: sqlite3.Connection, user_id: str, order_id: str):
        return db.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id,user_id)).fetchone()

    def list_orders(self, db: sqlite3.Connection, user_id: str, limit: int):
        return db.execute("SELECT * FROM orders WHERE user_id=? ORDER BY placed_at DESC,id DESC LIMIT ?",
                          (user_id,limit)).fetchall()

    def update_status(self, db: sqlite3.Connection, user_id: str, order_id: str, status: str, now: int):
        db.execute("UPDATE orders SET status=?,updated_at=? WHERE user_id=? AND id=?",
                   (status,now,user_id,order_id))

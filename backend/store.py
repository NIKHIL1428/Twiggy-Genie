"""Persistent user store. Raw bearer tokens and passwords are never persisted."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from .models import Account, Profile

TOKEN_TTL_SECONDS = 24 * 60 * 60

def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=64)

def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE,
                    salt BLOB,
                    password_hash BLOB,
                    profile TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tokens (
                    digest TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS tokens_user ON tokens(user_id);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _issue(self, db, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM tokens WHERE expires_at <= ?", (int(time.time()),))
        db.execute("INSERT INTO tokens VALUES (?, ?, ?)",
                   (token_digest(token), user_id, int(time.time()) + TOKEN_TTL_SECONDS))
        return token

    def create_user(self, profile: Profile, email: str | None = None, password: str | None = None) -> str:
        profile = profile.with_location()
        user_id = str(uuid.uuid4())
        salt = secrets.token_bytes(16) if password is not None else None
        digest = password_hash(password, salt) if salt is not None else None
        with self.connection() as db:
            db.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?)",
                       (user_id, email.casefold() if email else None, salt, digest, profile.model_dump_json()))
            return self._issue(db, user_id)

    def login(self, email: str, password: str) -> str | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM users WHERE email = ?", (email.strip().casefold(),)).fetchone()
            salt = row["salt"] if row else bytes(16)
            digest = password_hash(password, salt)
            if row is None or not hmac.compare_digest(row["password_hash"], digest):
                return None
            return self._issue(db, row["id"])

    def authenticate(self, token: str) -> Account | None:
        with self.connection() as db:
            row = db.execute("""SELECT users.* FROM tokens JOIN users ON users.id = tokens.user_id
                WHERE tokens.digest = ? AND tokens.expires_at > ?""",
                (token_digest(token), int(time.time()))).fetchone()
            if row is None:
                return None
            return Account(id=row["id"], email=row["email"], profile=Profile.model_validate_json(row["profile"]))

    def update_profile(self, user_id: str, profile: Profile) -> Profile:
        profile = profile.with_location()
        with self.connection() as db:
            db.execute("UPDATE users SET profile = ? WHERE id = ?", (profile.model_dump_json(), user_id))
        return profile

    def revoke(self, token: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM tokens WHERE digest = ?", (token_digest(token),))

def default_db_path() -> Path:
    return Path(os.environ.get("TWIGGY_DB", str(Path(__file__).resolve().parent.parent / "twiggy.sqlite3")))

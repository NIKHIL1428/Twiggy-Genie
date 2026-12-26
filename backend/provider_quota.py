"""Persistent, atomic request-attempt caps for a single evaluation deployment.

The caps are application-defined (not a token or billing guarantee). All
accounts share a global rolling limit, including newly minted eval identities.
Rejected provider calls remain counted; no request body or key is stored.
"""
from dataclasses import dataclass
import hashlib
import os
import sqlite3
import time

@dataclass(frozen=True)
class QuotaLimits:
    global_minute: int=4
    global_day: int=100
    account_minute: int=2
    account_day: int=20
    cooldown_seconds: int=60

    def __post_init__(self):
        if any(type(n) is not int or n<1 or n>100000 for n in (
            self.global_minute,self.global_day,self.account_minute,self.account_day,self.cooldown_seconds)):
            raise ValueError("Provider quota settings must be positive bounded integers")

    @classmethod
    def from_env(cls):
        defaults=cls()
        return cls(**{field:int(os.getenv("LLM_QUOTA_"+field.upper(),str(getattr(defaults,field))))
                      for field in cls.__dataclass_fields__})


class QuotaBlocked(Exception):
    """A safe planner status, never a provider response or credential."""


class ProviderQuota:
    def __init__(self,store,limits=None,clock=time.time):
        self.store,self.limits,self.clock=store,limits or QuotaLimits(),clock
        with store.connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS provider_attempt_budget (
                occurred_at REAL NOT NULL,
                actor_digest TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS provider_attempt_time ON provider_attempt_budget(occurred_at);
            CREATE INDEX IF NOT EXISTS provider_attempt_actor ON provider_attempt_budget(actor_digest, occurred_at);
            CREATE TABLE IF NOT EXISTS provider_cooldown (
                id INTEGER PRIMARY KEY CHECK(id=1),
                until_at REAL NOT NULL
            );
            """)

    def reserve(self,actor):
        """Reserve exactly one outbound attempt before contacting the provider."""
        if not actor:
            raise QuotaBlocked("provider_local_quota_missing_actor")
        digest=hashlib.sha256(actor.encode("utf-8")).hexdigest()
        try:
            with self.store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                now=self.clock()
                db.execute("DELETE FROM provider_attempt_budget WHERE occurred_at <= ?",(now-86400,))
                cooldown=db.execute("SELECT until_at FROM provider_cooldown WHERE id=1").fetchone()
                if cooldown and cooldown["until_at"]>now:
                    raise QuotaBlocked("provider_local_cooldown")
                checks=(
                    (60,None,self.limits.global_minute,"provider_local_global_minute_limit"),
                    (86400,None,self.limits.global_day,"provider_local_global_day_limit"),
                    (60,digest,self.limits.account_minute,"provider_local_account_minute_limit"),
                    (86400,digest,self.limits.account_day,"provider_local_account_day_limit"),
                )
                for window,account,cap,status in checks:
                    sql="SELECT count(*) FROM provider_attempt_budget WHERE occurred_at > ?"
                    params=[now-window]
                    if account is not None:
                        sql+=" AND actor_digest=?"
                        params.append(account)
                    if db.execute(sql,params).fetchone()[0]>=cap:
                        raise QuotaBlocked(status)
                db.execute("INSERT INTO provider_attempt_budget VALUES (?,?)",(now,digest))
        except sqlite3.Error:
            # A failed guard must never silently allow a provider call.
            raise QuotaBlocked("provider_local_quota_unavailable") from None

    def rate_limited(self):
        """Persist a shared cooldown following an observed provider HTTP 429."""
        try:
            with self.store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                until=self.clock()+self.limits.cooldown_seconds
                db.execute("""INSERT INTO provider_cooldown VALUES (1,?)
                    ON CONFLICT(id) DO UPDATE SET until_at=max(until_at,excluded.until_at)""",(until,))
        except sqlite3.Error:
            # The rejected attempt remains reserved. Subsequent reservations
            # will themselves fail closed if storage is still unavailable.
            pass

"""Single-worker application ingress limits; not upstream DDoS protection."""
from collections import deque
from dataclasses import dataclass
import math
import os
import threading
import time

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from .mcp_tools import bearer_token


@dataclass(frozen=True)
class IngressLimits:
    global_minute: int = 600
    signup_minute: int = 60
    login_minute: int = 60
    account_minute: int = 180
    chat_minute: int = 20
    max_body_bytes: int = 65536

    def __post_init__(self):
        if any(type(v) is not int or not 1 <= v <= 1048576 for v in vars(self).values()):
            raise ValueError("Ingress limits must be positive bounded integers")

    @classmethod
    def from_env(cls):
        defaults = cls()
        return cls(**{name: int(os.getenv("TWIGGY_INGRESS_" + name.upper(), str(value)))
                      for name, value in vars(defaults).items()})


class RollingLimiter:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.buckets = {}
        self.last_sweep = clock()

    def take(self, key, limit):
        """Consume one request or return whole seconds until the next slot."""
        with self.lock:
            now = self.clock()
            cutoff = now - 60
            if now - self.last_sweep >= 60:
                self.buckets = {k: q for k, q in self.buckets.items() if q and q[-1] > cutoff}
                self.last_sweep = now
            q = self.buckets.setdefault(key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                return max(1, math.ceil(q[0] + 60 - now))
            q.append(now)
            return None


class IngressGuard:
    def __init__(self, app, store, limits=None):
        self.app, self.store = app, store
        self.limits = limits or IngressLimits.from_env()
        self.limiter = RollingLimiter()

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        if scope["type"] != "http" or not (path == "/api" or path.startswith("/api/") or path == "/mcp"):
            return await self.app(scope, receive, send)

        async def reject(key, cap):
            retry = self.limiter.take(key, cap)
            if retry is not None:
                await JSONResponse({"detail": "Request rate limit exceeded", "code": "ingress_rate_limit"},
                                   status_code=429, headers={"Retry-After": str(retry), "Cache-Control": "no-store"})(scope, receive, send)
                return True
            return False

        # Never trust client-provided forwarded IPs. Global limits apply even to unauthenticated requests.
        if await reject("global", self.limits.global_minute):
            return
        if path in ("/api/auth/signup", "/api/eval/token") and await reject("signup", self.limits.signup_minute):
            return
        if path == "/api/auth/login" and await reject("login", self.limits.login_minute):
            return

        lengths = [v for k, v in scope.get("headers", []) if k.lower() == b"content-length"]
        if lengths and (len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 10):
            return await JSONResponse({"detail": "Invalid content length"}, status_code=400)(scope, receive, send)
        if lengths and int(lengths[0]) > self.limits.max_body_bytes:
            return await JSONResponse({"detail": "Request body too large"}, status_code=413)(scope, receive, send)

        auth = [v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == b"authorization"]
        token = bearer_token(auth[0]) if len(auth) == 1 else None
        actor = await run_in_threadpool(self.store.authenticate, token) if token else None
        if actor:
            if await reject(("account", actor.id), self.limits.account_minute):
                return
            if path in ("/api/genie/chat", "/api/genie/chat/stream") and await reject(("chat", actor.id), self.limits.chat_minute):
                return

        # Buffer only bounded request bodies before routing; response streaming remains untouched.
        # Read chunked payloads too, so missing Content-Length cannot bypass the bound.
        if scope.get("method") in ("POST", "PUT", "PATCH", "DELETE"):
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > self.limits.max_body_bytes:
                    return await JSONResponse({"detail": "Request body too large"}, status_code=413)(scope, receive, send)
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            delivered = False
            original_receive = receive

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await original_receive()

            receive = replay
        return await self.app(scope, receive, send)

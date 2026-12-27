import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.ingress import IngressGuard, IngressLimits, RollingLimiter


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.now = 100.0

        async def app(scope, receive, send):
            self.calls.append(scope["path"])
            if scope["method"] == "POST":
                self.body = (await receive())["body"]
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        self.guard = IngressGuard(app, SimpleNamespace(authenticate=lambda token: SimpleNamespace(id="account-a" if token in ("a", "a2") else "account-b") if token in ("a", "a2", "b") else None),
                                  IngressLimits(global_minute=50, signup_minute=2, login_minute=2, account_minute=10, chat_minute=2, max_body_bytes=8))
        self.guard.limiter = RollingLimiter(lambda: self.now)

    def request(self, path, method="POST", headers=(), chunks=(b"",)):
        scope = {"type": "http", "path": path, "method": method, "headers": headers}
        events = iter([{"type": "http.request", "body": chunk, "more_body": i+1 < len(chunks)} for i, chunk in enumerate(chunks)])
        sent = []

        async def receive():
            return next(events)

        async def send(message):
            sent.append(message)

        async def direct(fn, *args):
            return fn(*args)

        # All fake ASGI awaits finish synchronously; no event loop/socket is needed.
        with patch("backend.ingress.run_in_threadpool", direct):
            coroutine = self.guard(scope, receive, send)
            with self.assertRaises(StopIteration):
                coroutine.send(None)
        return sent[0]["status"], dict(sent[0]["headers"])

    def test_signup_limit_shared_across_endpoints_and_fake_ips(self):
        self.assertEqual(self.request("/api/eval/token")[0], 200)
        self.assertEqual(self.request("/api/auth/signup")[0], 200)
        status, headers = self.request("/api/eval/token", headers=[(b"x-forwarded-for", b"192.0.2.4")])
        self.assertEqual(status, 429)
        self.assertEqual(headers[b"retry-after"], b"60")
        self.assertEqual(len(self.calls), 2)
        self.now += 60
        self.assertEqual(self.request("/api/eval/token")[0], 200)

    def test_chat_limit_shared_by_stream_and_rotated_tokens(self):
        self.assertEqual(self.request("/api/genie/chat", headers=[(b"authorization", b"Bearer a")])[0], 200)
        self.assertEqual(self.request("/api/genie/chat/stream", headers=[(b"authorization", b"Bearer a2")])[0], 200)
        self.assertEqual(self.request("/api/genie/chat", headers=[(b"authorization", b"Bearer a")])[0], 429)
        self.assertEqual(self.request("/api/genie/chat", headers=[(b"authorization", b"Bearer b")])[0], 200)
        self.assertEqual(self.request("/api/profile", method="GET", headers=[(b"authorization", b"Bearer a")])[0], 200)

    def test_declared_and_chunked_body_limits(self):
        self.assertEqual(self.request("/mcp", headers=[(b"content-length", b"9")])[0], 413)
        self.assertEqual(self.request("/api/cart/items", chunks=(b"12345", b"6789"))[0], 413)
        self.assertEqual(self.request("/mcp", chunks=(b"1234", b"5678"))[0], 200)
        self.assertEqual(self.body, b"12345678")
        self.assertEqual(len(self.calls), 1)

    def test_global_limit_cannot_block_health(self):
        self.guard.limits = IngressLimits(global_minute=1)
        self.assertEqual(self.request("/mcp")[0], 200)
        self.assertEqual(self.request("/api/profile", method="GET")[0], 429)
        self.assertEqual(self.request("/health", method="GET")[0], 200)

    def test_limiter_expires_inactive_buckets(self):
        limiter = RollingLimiter(lambda: self.now)
        limiter.take("old", 1)
        self.now += 61
        limiter.take("new", 1)
        self.assertEqual(list(limiter.buckets), ["new"])

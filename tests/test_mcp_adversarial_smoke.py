"""Exercise the hosted checklist against real registered tools, without sockets."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import mcp_adversarial_smoke as smoke


class ReadinessTests(unittest.TestCase):
    def test_readiness_retries_timeout_and_gateway_error(self):
        from unittest.mock import Mock
        probe = Mock(side_effect=[TimeoutError(), HTTPError("http://localhost", 503, "unavailable", None, None), None])
        sleep = Mock()
        with contextlib.redirect_stdout(io.StringIO()):
            smoke.wait_for_mcp(probe, sleep=sleep)
        self.assertEqual(probe.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_readiness_does_not_retry_security_failure(self):
        from unittest.mock import Mock
        probe = Mock(side_effect=AssertionError("Expected HTTP 401"))
        with self.assertRaises(AssertionError):
            smoke.wait_for_mcp(probe, sleep=lambda _: None)
        probe.assert_called_once()

    def test_readiness_timeout_is_bounded(self):
        from unittest.mock import Mock
        probe = Mock(side_effect=TimeoutError())
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "before any test account"):
            smoke.wait_for_mcp(probe, attempts=2, sleep=lambda _: None)
        self.assertEqual(probe.call_count, 2)


@unittest.skipUnless(find_spec("mcp"), "Official MCP SDK not installed")
class AdversarialSmokeTests(unittest.TestCase):
    def test_all_cases_against_registered_mcp_tools(self):
        from backend.mcp_auth import McpBearerGate
        from backend.models import Profile
        from mcp.server.context import ServerRequestContext
        from mcp.server.mcpserver import Context
        from mcp.server.mcpserver.exceptions import ToolError
        from starlette.requests import Request

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"TWIGGY_DB": str(Path(tmp) / "import.sqlite3")}):
                from backend.asgi import create_full_app
                app = create_full_app(Path(tmp) / "test.sqlite3")
            store, server = app.state.store, app.state.mcp
            gate = McpBearerGate(None, store, allowed_hosts={"localhost"})
            tools = {t.name: t for t in server._tool_manager.list_tools()}

            def local_post(url, payload, headers=None):
                headers = [(b"host", b"localhost")]+[(k.lower().encode(), v.encode()) for k,v in (headers or {}).items()]
                error = gate.authorized(headers)
                if error:
                    raise HTTPError(url, error[0], "denied", None, None)
                method = payload["method"]
                if method == "initialize":
                    result = {"protocolVersion": "2025-11-25"}
                elif method == "notifications/initialized":
                    return {}, {}
                elif method == "tools/call":
                    request = Request({"type": "http", "method": "POST", "path": "/mcp", "headers": headers})
                    ctx = Context(request_context=ServerRequestContext(session=None, lifespan_context=None,
                        protocol_version="2025-11-25", method=method, request=request), mcp_server=server)
                    params = payload["params"]
                    try:
                        data = tools[params["name"]].fn(ctx, **params["arguments"])
                        result = {"structuredContent": data.model_dump(mode="json")}
                    except ToolError as exc:
                        result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
                else:
                    raise AssertionError(f"Unexpected test method: {method}")
                return {"result": result}, {}

            def local_request(client, path, method="GET", body=None, token=None, expected=200):
                if path == "/api/eval/token":
                    return json.dumps({"token": store.create_user(Profile.model_validate(body))}).encode()
                if path == "/api/auth/logout":
                    store.revoke(token)
                    return b""
                raise AssertionError(f"Unexpected REST path: {path}")

            output = io.StringIO()
            with patch.object(smoke, "post", local_post), patch.object(smoke.Client, "request", local_request), contextlib.redirect_stdout(output):
                smoke.run("http://localhost:8000")
            self.assertIn("PASS: 17 hosted adversarial checks; zero LLM calls", output.getvalue())

"""SDK-level registration and direct tool execution without network sockets."""
import os
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path
from importlib.util import find_spec

@unittest.skipUnless(find_spec("mcp"),"Official MCP SDK not installed")
class SDKTests(unittest.TestCase):
    def setUp(self):
        from backend.models import Profile
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        with patch.dict(os.environ,{"TWIGGY_DB":str(Path(self.temp.name)/"import.sqlite3")}):
            from backend.asgi import create_full_app
            self.app=create_full_app(Path(self.temp.name)/"test.sqlite3")
        self.server=self.app.state.mcp
        self.tools={t.name:t for t in self.server._tool_manager.list_tools()}
        self.store=self.app.state.store
        profile=Profile(diet="veg",city="Bengaluru",budget=500)
        self.token=self.store.create_user(profile)
        self.other=self.store.create_user(profile)

    def context(self,token):
        from mcp.server.context import ServerRequestContext
        from mcp.server.mcpserver import Context
        from starlette.requests import Request
        request=Request({"type":"http","method":"POST","path":"/mcp","headers":[
            (b"authorization",("Bearer "+token).encode())]})
        ctx=ServerRequestContext(session=None,lifespan_context=None,protocol_version="2025-11-25",
                                 method="tools/call",request=request)
        return Context(request_context=ctx,mcp_server=self.server)

    def test_registered_tools_have_schemas_and_no_context_input(self):
        from backend.mcp_tools import REQUIRED_TOOLS,OPTIONAL_TOOLS
        self.assertEqual(set(self.tools),set(REQUIRED_TOOLS+OPTIONAL_TOOLS))
        for tool in self.tools.values():
            self.assertNotIn("ctx",tool.parameters.get("properties",{}))
            self.assertNotIn("user_id",tool.parameters.get("properties",{}))
            self.assertTrue(tool.output_schema)

    def test_sdk_registered_functions_and_request_header_binding(self):
        from mcp.server.mcpserver.exceptions import ToolError
        ctx=self.context(self.token)
        other=self.context(self.other)
        def call(name,context=ctx,**kwargs):
            return self.tools[name].fn(context,**kwargs)
        self.assertTrue(call("search_restaurants").restaurants)
        self.assertTrue(call("get_menu",restaurant_id="R001").items)
        self.assertEqual(call("add_to_cart",dish_id="D0001").total,343)
        self.assertEqual(call("view_cart",other).total,0)
        preview=call("preview_order")
        with self.assertRaises(ToolError):
            call("place_order",other,confirmation_id=preview.confirmation_id)
        placement=call("place_order",confirmation_id=preview.confirmation_id)
        self.assertEqual(placement.status,"PLACED")
        self.assertEqual(call("track_order",order_id=placement.order_id).order_id,placement.order_id)
        self.assertEqual(call("cancel_order",order_id=placement.order_id).status,"CANCELLED")

    def test_invalid_bearer_is_explicit_tool_error(self):
        from mcp.server.mcpserver.exceptions import ToolError
        with self.assertRaisesRegex(ToolError,"unauthorized"):
            self.tools["view_cart"].fn(self.context("bad-token"))

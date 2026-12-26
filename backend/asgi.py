"""Unified deployable REST + authenticated Streamable HTTP MCP application."""
from contextlib import asynccontextmanager
from pathlib import Path
from .main import create_app
from .mcp_auth import McpBearerGate
from .mcp_server import build_mcp_server
from .mcp_tools import ToolFacade

def create_full_app(db_path: str|Path|None=None):
    @asynccontextmanager
    async def lifespan(app):
        async with server.session_manager.run():
            yield

    app=create_app(db_path,lifespan=lifespan)
    services=app.state
    facade=ToolFacade(services.store,services.catalogue,services.cart,services.checkout,services.orders)
    server=build_mcp_server(facade)
    # The root mount comes after all REST routes, preserving the SDK's exact /mcp path.
    # Host and Origin checks run in our bearer gate, including deployed custom hosts.
    transport=server.streamable_http_app(host="0.0.0.0",streamable_http_path="/mcp",
                                         stateless_http=True,json_response=True)
    app.mount("/",McpBearerGate(transport,services.store),name="mcp")
    app.state.mcp=server
    app.state.tool_facade=facade
    return app

app=create_full_app()

"""Transport security for the MCP endpoint; no client-supplied owner IDs."""
import os
from urllib.parse import urlsplit
from starlette.responses import JSONResponse
from .mcp_tools import bearer_token
from .store import Store

def configured_csv(name: str,default: str) -> frozenset[str]:
    return frozenset(v.strip().lower() for v in os.getenv(name,default).split(",") if v.strip())

class McpBearerGate:
    def __init__(self, app, store: Store, allowed_hosts=None, allowed_origins=None):
        self.app,self.store=app,store
        self.allowed_hosts=frozenset(allowed_hosts) if allowed_hosts is not None else configured_csv(
            "TWIGGY_MCP_ALLOWED_HOSTS","localhost,127.0.0.1,::1")
        self.allowed_origins=frozenset(allowed_origins) if allowed_origins is not None else configured_csv(
            "TWIGGY_MCP_ALLOWED_ORIGINS","http://localhost:8000,http://127.0.0.1:8000,http://localhost:6274,http://127.0.0.1:6274")

    def authorized(self, headers: list[tuple[bytes,bytes]]) -> tuple[int,str] | None:
        def get_all(name):
            return [value.decode("latin-1") for key,value in headers if key.lower()==name]
        hosts=get_all(b"host")
        if len(hosts)!=1:
            return 400,"Invalid Host header"
        try:
            parsed=urlsplit("http://"+hosts[0])
            if parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                return 400,"Invalid Host header"
            if parsed.hostname not in self.allowed_hosts:
                return 403,"Host not allowed"
            _=parsed.port
        except ValueError:
            return 400,"Invalid Host header"
        origins=get_all(b"origin")
        if len(origins)>1 or (origins and origins[0].lower() not in self.allowed_origins):
            return 403,"Origin not allowed"
        auth=get_all(b"authorization")
        token=bearer_token(auth[0]) if len(auth)==1 else None
        if not token or self.store.authenticate(token) is None:
            return 401,"Valid bearer token required"
        return None

    async def __call__(self,scope,receive,send):
        if scope["type"]=="http" and scope["path"].rstrip("/")=="/mcp":
            error=self.authorized(scope.get("headers",[]))
            if error:
                status,detail=error
                headers={"WWW-Authenticate":"Bearer"} if status==401 else None
                await JSONResponse({"detail":detail},status_code=status,headers=headers)(scope,receive,send)
                return
        await self.app(scope,receive,send)

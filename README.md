# Twiggy Genie

Order food from any AI assistant over MCP, or through Twiggy's own Genie chat.

## Development status

- **M1 (foundation):** persistent signup, login, logout, bearer tokens and per-user profiles.
- **M2-M6:** commerce, MCP, agent, code-level ordering guards and end-to-end evaluations are upcoming.

## Run locally

Requires Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn backend.main:app --reload
```

Health: http://127.0.0.1:8000/health. Interactive API docs: http://127.0.0.1:8000/docs.

## Get an evaluation token

```powershell
$body = @{diet="veg"; allergens=@("peanut"); city="Delhi"; budget=500} | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/profile -Headers @{Authorization="Bearer $($result.token)"}
```

Every evaluation call creates a fresh account. Tokens expire after 24 hours and are stored only as SHA-256 digests. SQLite persists local state; set TWIGGY_DB to override its path. Use the eval endpoint in a dedicated evaluation deployment.

The MCP endpoint is not yet implemented, but it will reuse this same bearer authentication.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The unit suite runs without network sockets. For the additional ASGI contract suite on an unrestricted local machine, run python -m unittest discover -s tests -p integration_auth.py -v.

See ARCHITECTURE.md for implementation decisions and the remaining project roadmap.

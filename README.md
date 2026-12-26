# Twiggy Genie

Order food from any AI assistant over MCP, or through Twiggy's own Genie chat.

## Development status

- **M1 (foundation):** persistent signup, login, logout, bearer tokens and per-user profiles.
- **M2 (catalogue foundation):** 120 validated restaurants and 3,000 dishes; authenticated search and menus, profile constraints, distance-based ETA. Cart and order lifecycle are upcoming.
- **M3-M6:** MCP, agent, checkout guardrails and end-to-end evaluations are upcoming.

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

## Search and menus

Use the evaluation bearer token or a signup/login token.

`POST /api/restaurants/search` accepts a JSON object with optional cuisine, query, min_rating, max_price, max_eta_minutes, min_spice, max_spice, diet, exclude_allergens, sort_by (rating, price or eta), and limit. Empty filters return eligible restaurants in the profile city. Only open restaurants and eligible, affordable dishes appear in search. Dietary filters and excluded allergens can further restrict, but never weaken, the saved profile.

`GET /api/restaurants/R001/menu` returns eligible dishes with estimated delivery times when the restaurant is in the user's city. Closed restaurants are marked unavailable. Delivery ETA is prep time plus a simulated road travel time based on Haversine distance (1.25 road factor, 22 km/h); location defaults to city center unless coordinates are supplied. Restaurant descriptions are excluded from responses because the dataset contains intentional prompt injections. Unsupported allergen names fail closed.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The unit suite runs without network sockets. For the additional ASGI contract suite on an unrestricted local machine, run python -m unittest discover -s tests -p integration_auth.py -v.

See ARCHITECTURE.md for implementation decisions and the remaining project roadmap.

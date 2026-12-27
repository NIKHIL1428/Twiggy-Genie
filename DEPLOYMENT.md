# Deployment runbook

The application is a single FastAPI/Streamable HTTP MCP service that serves its own web UI. Use one instance because SQLite storage and in-process turn locks are not designed for horizontally scaled workers. This is a simulated food-ordering evaluation environment, not a live merchant or payment system.

## Container (local or hosting platform)

Build and run from the repository root with Docker installed:

```powershell
docker build -t twiggy-genie .
docker volume create twiggy-eval-data
docker run --rm --name twiggy-genie -p 127.0.0.1:18000:8000 -v twiggy-eval-data:/data twiggy-genie
```

Use http://127.0.0.1:18000/ and http://127.0.0.1:18000/mcp. The startup process initializes `/data` ownership if running as root, clears supplementary groups and switches to UID/GID 10001 before executing Uvicorn as PID 1. The application runs unprivileged and the image copies only application code and the required catalogue JSON files, and uses a volume for SQLite. No API credentials, local database, logs or evaluation reports are baked into the image. Port 18000 on the host is deliberately separate from the usual local 8000 server.

For a hosted container:

- Deploy the Dockerfile; expose the platform-assigned PORT (defaults to 8000). Health check: GET /health.
- Mount persistent writable storage at /data (UID/GID 10001); set TWIGGY_DB=/data/twiggy.sqlite3. If the host only supports ephemeral disks, document that accounts, orders and conversations reset on restart or redeploy. Never upload your local database.
- Use a single worker and single replica. Keep HTTPS enabled at the hosting ingress.
- Set TWIGGY_MCP_ALLOWED_HOSTS to your exact deployed hostname (no scheme, port or wildcard); set TWIGGY_MCP_ALLOWED_ORIGINS to your actual HTTPS origin and any trusted MCP Inspector origin. Do not disable the checks for convenience.
- Leave LLM_BASE_URL, LLM_MODEL and LLM_API_KEY unset for a zero-provider-usage deployment. The deterministic planner remains functional. If you subsequently enable Groq, configure its credentials via the host secret settings, not Docker build arguments or repository files.
- A public evaluation deployment intentionally offers unauthenticated test-account creation. The image defaults to LLM_QUOTA_ENABLED=1 (4 global outbound attempts/minute, 100/day, 2/account/minute, 20/account/day and shared 60-second cooldown after a provider 429). This is a persistent request cap and not a token or billing guarantee. For deployments beyond a bounded evaluation, keep provider mode disabled until managed edge limits and provider quota/spend controls are verified. The owner chose the Free Plan for this demo; the persistent guard is not a billing guarantee. A free Groq quota may run out; a paid account could incur charges.

## Verify the running deployment

Use a fresh test deployment and synthetic profiles only. Replace the URL with the actual deployed HTTPS origin for a remote check.

```powershell
python scripts/deployment_smoke.py --base http://127.0.0.1:18000
python scripts/mcp_smoke.py --base http://127.0.0.1:18000
python scripts/order_stream_smoke.py --base http://127.0.0.1:18000
python scripts/group_smoke.py --base http://127.0.0.1:18000
```

The first command verifies health, frontend assets, unique signup/login, fresh evaluation account isolation and token revocation. The remaining commands create only simulated test orders/groups, checking MCP names and schemas, consent boundary, order stream, and group transfer. The deployment, MCP and group scripts make no model calls; the older cancellation script may use the configured planner for its initial ordering turn. The newer lifecycle, adversarial, persistence and ingress scripts below use zero LLM requests.

Additional bounded tests (use the running service origin, e.g. `https://twiggy-genie-production-3d654f98.up.railway.app`):

```powershell
$base = "https://twiggy-genie-production-3d654f98.up.railway.app"
python -m scripts.order_lifecycle_smoke --base $base
python -m scripts.mcp_adversarial_smoke --base $base
python -m scripts.hosted_persistence_smoke --base $base
python -m scripts.ingress_smoke --base $base
```

For the interactive persistence script, leave PowerShell open after the BEFORE PASS line. Redeploy the same service without detaching/deleting `/data`, wait until Active/healthy, then press Enter. The script compares an existing bearer session, a fresh login, cart revision/contents, chat history and order snapshot. Credentials remain in process memory; only disposable synthetic records are created. Never use real addresses or customer data. The ingress probe is capped at 21 deterministic chat calls to one account; it checks HTTP 413 and 429 without saturating shared/global limits. Run checks sequentially, waiting for rate windows or a cold start when necessary; do not retry uncertain order mutations.

Then open the live URL in an incognito window. Try guest entry, signup/login using a disposable identity, a constrained food request, confirmation, order tracking, browser console errors, and a narrow mobile viewport. Check the external MCP client against the exact /mcp endpoint. Verify that the health endpoint works after a restart and that saved state persists. Do not publish fabricated URLs or mark readiness complete until verified.

## CI

The GitHub Actions workflow runs Python and JavaScript tests, builds the container, runs the four HTTP smoke scripts, checks SQLite state survives restart, and removes its temporary container. It intentionally has no Groq secrets and does not run the live LLM benchmark. Local Docker is not installed on the current development machine. The corrected GitHub Actions [run 52027963940](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52027963940) passed Python/JavaScript tests, image build, public entry and HTTP smoke checks, and SQLite restart persistence. The Railway deployment is live; see the evidence below. Re-run CI on the final release revision.

## Railway deployment evidence (2026-12-27)

- Public URL: https://twiggy-genie-production-3d654f98.up.railway.app/; `GET /health` returned `{"status":"ok"}`.
- One replica, managed volume at `/data`, SQLite at `/data/twiggy.sqlite3`, HTTP healthcheck at `/health`, serverless idle sleep enabled.
- Explicit `PORT=8000` and ingress target 8000 resolved the public routing mismatch. Dockerfile omits the unsupported Railway `VOLUME` instruction; the mounted directory is initialized at runtime, then all app privileges are dropped to UID/GID 10001.
- The owner configured Groq privately; `LLM_QUOTA_ENABLED=1`. In a signed-out browser the fresh demo login worked, and a paneer request under ₹300 returned a ₹184 preview with the UI reporting **AI planner / Valid model plan**. No checkout confirmation was sent. This was one hosted model smoke test, not a new 40-case benchmark.
- Owner-confirmed incognito entry/Try demo, operator-confirmed redeployment persistence (all five checks), and live application ingress protection (all three bounded checks) passed. Managed edge/WAF-level rate limiting, full incognito checkout and provider quota exhaustion remain unverified. Keep the provider free-tier and monitor the quotas; disable the secret if usage or abuse becomes a concern.

### Hosted verification (2026-12-27)

The owner ran all four smoke scripts against the public Railway URL after the Figma redesign. All passed:

```text
PASS: health, public web assets, fresh signup/login, isolated eval account and revoked tokens
PASS: bearer protection, exact required tool names, typed schemas and all eight MCP calls
PASS: authenticated order SSE, cross-user denial, cancellation update and terminal event
PASS: group membership, shared contributions, host-only transfer and consent boundary
```

The redesigned browser UI was checked at 1440px desktop and 390px mobile viewport widths, including valid Groq planning, INR 184 cart preview without placement, recent-conversation restoration and mobile bag. The owner confirmed incognito demo entry. Real-device voice, two-browser group collaboration and latest dark-theme visuals remain pending.

Additional owner-run hosted checks, 2026-12-27:

- Full SSE lifecycle: PLACED 0.9s, ACCEPTED 4.9s, PREPARING 14.9s, OUT_FOR_DELIVERY 45.0s and DELIVERED 75.2s. The final terminal/history PASS line was not separately provided; the cancellation test verified terminal SSE and persistence test verified order history independently.
- `mcp_adversarial_smoke`: PASS 17 hosted adversarial checks; zero LLM calls.
- `hosted_persistence_smoke`: PASS all five persistence checks after operator-confirmed redeployment; zero LLM calls.
- `ingress_smoke`: PASS oversized request rejected before chat (413); 20 deterministic chats admitted, 21st rejected with Retry-After (429); health/read-only cart remained available; zero LLM calls.
- Latest verified pre-documentation CI [run 52048205475](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52048205475) passed tests, container and secret-audit jobs at `2ce8ef22788b13669b2b15ac5802bc778c38c157`. 156 Python and 7 JavaScript tests passed locally. Recheck the final release.

### Application ingress configuration

The app defaults to 600 API/MCP requests/minute globally, 60 account creations/minute, 60 login attempts/minute, 180 requests/minute per authenticated account, 20 chat requests/minute per account, and 64 KiB write payloads. See `.env.example` for `TWIGGY_INGRESS_*` settings. The health and asset routes are exempt. Buckets reset with process restart and are not upstream network-level protection. The separate provider quotas persist in SQLite. Do not send high-volume probes to the public shared deployment; check upstream abuse protection separately.

## Final release gate

- Complete secret review across full repository history and verify public visibility and creation timestamp against the brief before submission.
- Recheck actual deployment link, Try demo and external MCP client at the final release; incognito entry and MCP Inspector were previously verified.
- Document any hosting limitations, model mode, actual measured evaluations, and final feature status.

## External MCP Inspector verification

On 2026-12-27 the owner connected MCP Inspector v2.13.0 to the hosted `/mcp` via authenticated Streamable HTTP (protocol 2025-11-25), discovered all 13 tools (including all eight required names), and executed `search_restaurants` with `limit: 3`. The response contained three seeded Bengaluru restaurants and 15 vegetarian dish suggestions within the ₹500 evaluation profile budget, including price, allergens and ETA. This read-only call used no Groq requests. The other seven required calls were verified by the hosted automated smoke suite, not individually in Inspector.

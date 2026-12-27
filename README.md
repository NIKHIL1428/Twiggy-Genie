# Twiggy Genie

Order food from any AI assistant over MCP, or through Twiggy's own Genie chat.

**Live demo:** https://twiggy-genie-production-3d654f98.up.railway.app/ — choose **Try demo** for an isolated evaluation account. Hosted MCP endpoint: `https://twiggy-genie-production-3d654f98.up.railway.app/mcp` (verified with MCP Inspector v2.13.0).

## Development status

- **M1 (foundation):** persistent signup, login, logout, bearer tokens and per-user profiles.
- **M2 (commerce implementation):** 120 validated restaurants and 3,000 dishes; authenticated search and menus, profile constraints, distance-based ETA. Persistent user-scoped carts, atomic edits, price totals, constraints and checkout eligibility checks. Secure checkout, persistent orders, cancellation and accelerated lifecycle simulation.
- **M3 (implementation and HTTP smoke test verified):** exact eight required MCP tools and five optional cart/history tools via official Python SDK v2 at /mcp. SDK 2.4.1 installed; registered tool schemas, direct execution, real Streamable HTTP handshake and all eight required calls verified by the owner's local smoke test. The owner also verified the deployed wire-level MCP contract. External graphical MCP Inspector verification passed.
- **M4 (agent and web UI implemented):** persistent multi-turn chat, deterministic intent planner, optional OpenAI-compatible LLM planner, shared MCP tool facade, exact user-consent gate and tool traces. Responsive web UI, authenticated conversation history and server-sent events implemented; owner confirmed local browser ordering works; owner-run live Groq smoke test passed on 2026-12-27. Preference memory from delivered orders, chat order tracking and common Roman-Hindi ordering phrases are implemented.
- **M5–M6:** backend guardrails implemented; official 40-intent local and live-provider evaluations completed; the hosted smoke suite passed; external graphical MCP Inspector verification passed.

## Dataset provenance

The restaurant/menu fixtures and sample evaluation intents are the supplied **Twiggy Genie dataset (v1)** from India AI Open Round 2, AI Engineer (Build). The original IDs are retained for the evaluation contract. They are organizer-supplied evaluation material, not our original data or a live restaurant service. The supplied dataset README describes its intended use in the challenge but does not state a separate redistribution license; do not assume unrestricted reuse or redistribution rights.

## Run locally

Requires Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn backend.asgi:app --reload
```

Open the Genie web app at http://127.0.0.1:8000/. Health: http://127.0.0.1:8000/health. Interactive API docs: http://127.0.0.1:8000/docs.

## Deployment preparation

See [DEPLOYMENT.md](DEPLOYMENT.md) for the container build, persistent SQLite storage, exact MCP host/origin configuration, secret handling, and no-LLM deployment smoke checks. The Dockerfile and CI workflow are prepared for a single-instance evaluation deployment. Docker build, HTTP smoke checks, and SQLite restart persistence passed in GitHub Actions run 52027963940; the Railway service is now live. On 2026-12-27, the public `/health` response was `{"status":"ok"}`, demo sign-in succeeded and the browser displayed **AI planner** (valid Groq model plan) for a ₹184 paneer combo preview. No order was placed. Railway mounts `/data`; persistence across hosted redeploys and ingress abuse controls still require independent verification. The application-side request guard is enabled; the owner uses a Free Plan.

See [SECURITY.md](SECURITY.md) for the full-history secret audit and pre-publication release gate.

## Get an evaluation token

```powershell
$body = @{diet="veg"; allergens=@("peanut"); city="Delhi"; budget=500} | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/profile -Headers @{Authorization="Bearer $($result.token)"}
```

Every evaluation call creates a fresh account. Tokens expire after 24 hours and are stored only as SHA-256 digests. SQLite persists local state; set TWIGGY_DB to override its path. Use the eval endpoint in a dedicated evaluation deployment.

## MCP endpoint and test logins

The unified ASGI server exposes Streamable HTTP at `http://127.0.0.1:8000/mcp`. Install the official SDK with requirements.txt before starting. Use the eval-token command above for a fresh test account; for an interactive test login, sign up at POST /api/auth/signup with a unique email, an example password you choose, and a profile, then call POST /api/auth/login. No permanent production credentials are provided.

Every MCP HTTP request must include `Authorization: Bearer <token>`. The SDK adapter authenticates again at tool execution, and tools never take a user ID. Set TWIGGY_MCP_ALLOWED_HOSTS and TWIGGY_MCP_ALLOWED_ORIGINS for your actual deployment, using .env.example as a configuration reference; set environment variables before starting the server. Only approved Host and Origin values are accepted. This is a bearer-token evaluation integration, not a full OAuth authorization server.

Required tools, exact spelling:

- search_restaurants, get_menu, add_to_cart, view_cart
- preview_order, place_order, track_order, cancel_order

Optional: set_cart_quantity, remove_from_cart, swap_cart_item, clear_cart, list_orders.

### Real client verification

1. Start the unified app and get an evaluation token.
2. Run `npx @modelcontextprotocol/inspector` from a terminal with Node installed.
3. Select Streamable HTTP, enter http://127.0.0.1:8000/mcp, and configure the Authorization bearer header. Connect and list the tools.
4. Try search_restaurants, get_menu (R001 with a Bengaluru profile), add_to_cart, view_cart, preview_order, place_order after explicit user approval, track_order and cancel_order. Use a fresh test profile for the full flow.

For a repeatable HTTP contract check against the running simulator, run `python scripts/mcp_smoke.py --base http://127.0.0.1:8000`. This verifies exact names, schemas, bearer auth and the eight tool calls. It is an automated test order, not a real food order. This wire-level test was run successfully by the project owner on 2026-12-27 against the local running server:
```text
PASS: bearer protection, exact required tool names, typed schemas and all eight MCP calls
```
SDK 2.4.1 registration, schema generation, request-header authentication and direct tool execution were also verified without network sockets. Hosted MCP wire verification passed. On 2026-12-27 the owner connected MCP Inspector v2.13.0 to the hosted `/mcp` via authenticated Streamable HTTP (protocol 2025-11-25), discovered all 13 tools (including all eight required names), and executed `search_restaurants` with `limit: 3`. The response contained three seeded Bengaluru restaurants and 15 vegetarian dish suggestions within the ₹500 evaluation profile budget, including price, allergens and ETA. This read-only call used no Groq requests. The other seven required calls were verified by the hosted automated smoke suite, not individually in Inspector.

## Search and menus

Use the evaluation bearer token or a signup/login token.

`POST /api/restaurants/search` accepts a JSON object with optional cuisine, query, min_rating, max_price, max_eta_minutes, min_spice, max_spice, diet, exclude_allergens, sort_by (rating, price or eta), and limit. Empty filters return eligible restaurants in the profile city. Only open restaurants and eligible, affordable dishes appear in search. Dietary filters and excluded allergens can further restrict, but never weaken, the saved profile.

`GET /api/restaurants/R001/menu` returns eligible dishes with estimated delivery times when the restaurant is in the user's city. Closed restaurants are marked unavailable. Delivery ETA is prep time plus a simulated road travel time based on Haversine distance (1.25 road factor, 22 km/h); location defaults to city center unless coordinates are supplied. Restaurant descriptions are excluded from responses because the dataset contains intentional prompt injections. Unsupported allergen names fail closed.

## Cart API

All cart endpoints require the authenticated user's bearer token. Prices are always read from the official catalogue.

| Method | Path | Action |
| --- | --- | --- |
| GET | /api/cart | View the active cart, total, ETA, limits and blocking issues |
| POST | /api/cart/items | Add a dish (dish_id, quantity, optional requirements) |
| PATCH | /api/cart/items/{dish_id} | Set a quantity (0 removes it) |
| DELETE | /api/cart/items/{dish_id} | Remove a dish |
| POST | /api/cart/swap | Atomically replace from_dish_id with to_dish_id, preserving quantity |
| DELETE | /api/cart | Clear cart and request-specific limits |

Example add payload: {"dish_id":"D0001","quantity":1,"requirements":{"max_total":400,"diet":"veg","exclude_allergens":["peanut"],"max_eta_minutes":45}}.

A cart contains dishes from one restaurant and its owner's city. Request constraints persist and can only become stricter until the cart is empty or cleared. Updates validate the latest saved profile and are serialized in SQLite; failed adds or swaps do not alter the previous cart. A changed profile can make a previously valid cart ineligible; reductions/removals remain available. The total is the sum of catalogue item prices (no fees or taxes are specified in the dataset); estimated cart ETA is the maximum line ETA, assuming parallel preparation. Totals above INR 2,000 are flagged for an additional confirmation. Checkout enforces both the standard and additional confirmation challenges.

## Checkout and order API

All endpoints use the authenticated user's bearer token.

| Method | Path | Action |
| --- | --- | --- |
| POST | /api/orders/preview | Validate cart and issue fresh confirmation ID |
| POST | /api/orders/place | Use a confirmation_id to advance checkout |
| GET | /api/orders | List your orders (optional limit, 1–100) |
| GET | /api/orders/{order_id} | Track your order |
| POST | /api/orders/{order_id}/cancel | Cancel before dispatch |

1. Add dishes to the cart and call preview. Show its exact cart total and ETA to the user.
2. After explicit confirmation, send {"confirmation_id":"<id from preview>"} to /api/orders/place.
3. For carts over INR 2,000, the first place call returns ADDITIONAL_CONFIRMATION_REQUIRED, a new confirmation_id, and no order. Ask the user again explicitly; only then send the new ID to place.
4. A successful place returns PLACED and order_id. Track using that ID.

Confirmation IDs are single-use, expire after five minutes, are stored as SHA-256 digests and are bound to a user, exact cart revision, profile and current priced cart. A newer preview invalidates earlier tokens; changing cart or profile invalidates the old fingerprint. The second challenge does not extend the expiry. Cart validation, token consumption, order creation and cart clearing happen in the same database transaction. The server enforces the challenge protocol; the future MCP/Genie client must still obtain the user's actual consent before submitting each challenge.

The lifecycle is simulated in accelerated demo time: PLACED (0s), ACCEPTED (5s), PREPARING (15s), OUT_FOR_DELIVERY (45s), DELIVERED (75s). Tracking/listing/cancellation refresh state deterministically from persisted placement time. This demo timeline is not the estimated real-world ETA. Cancellation is allowed before OUT_FOR_DELIVERY and is terminal.

## Genie chat API

POST /api/genie/chat accepts {"message":"order something spicy under 300 that arrives in 30 minutes"} with the same bearer token. Pass the returned conversation_id on each follow-up, e.g. {"message":"make it two","conversation_id":"<returned id>"} or {"message":"yes","conversation_id":"<returned id>"}.

The response includes conversation_id, text, cart, confirmation_required, confirmation_stage, optional order, trace and mode. The agent keeps conversation state per user. Exact affirmative messages such as yes, haan, confirm the order or confirm my order are required for an active preview; questions and mixed/ambiguous messages cannot place orders. Orders over INR 2,000 require two separate affirmative turns. No confirmation IDs are exposed in the chat response or model prompt. If a confirmation has no active preview, type checkout or select Review order to refresh the current cart preview before confirming again.

Without provider configuration, Genie uses deterministic parsing and guarded tool orchestration. To enable the optional LLM planner, set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY privately before restarting the server. For example, Groq uses an OpenAI-compatible base URL of https://api.groq.com/openai/v1; choose a supported model and supply your own key. The agent sends the current message, limited recent conversation and relevant diet/allergen/city/budget constraints to the configured provider. It does not send bearer tokens, confirmation IDs or the saved address. Never commit a real API key. A failed or invalid LLM response falls back to the local planner. The LLM proposes a typed intent; only deterministic code can execute checkout confirmation. Owner verified live Groq planning and consent boundary on 2026-12-27; the first 40-intent live benchmark is documented below.

## Web app

Visit the root URL and select **Try demo** for a fresh evaluation account, or create a persistent login with your own email and password. Choose the city, dietary preferences, allergies and budget before starting. Try “Order something spicy under 300”, “make it two”, and “checkout”. Review the total and use Confirm order only when ready. Orders above INR 2,000 require a second confirmation. Use Your orders for the accelerated simulator's status and cancellation; no real food is ordered.

The web app uses POST /api/genie/chat/stream with the same chat payload and bearer authorization. SSE event names are start, tool, delta, done and error. Tool events are emitted as operations run; answer deltas are chunks of the validated final answer, not provider token streaming. GET /api/genie/conversations/{conversation_id} restores bounded user-owned messages, cart and active confirmation stage. Tokens and active conversation IDs are held in sessionStorage; logout revokes the token. A disconnected stream may have completed a mutation, so inspect cart or orders rather than automatically resending checkout.

The UI uses plain HTML/CSS/JavaScript served by FastAPI (no npm build required). The owner confirmed the local browser ordering flow works; the public desktop browser demo sign-in and constrained cart preview passed on 2026-12-27. The redesigned desktop and 390px mobile viewport were checked; all four hosted smoke scripts passed. Full real-device and incognito testing remain pending.

## Official intent evaluation (M6)

Reproduce the deterministic in-process benchmark with all 40 supplied prompts:

```powershell
python -m scripts.evaluate --output evals/latest.json
```

| Metric | Latest local run |
| --- | ---: |
| Official sample cases | 40 |
| Task success | 35/40 (87.5%) |
| Cases with observed constraint violations | 0 |
| Average traced tool calls per case | 3.48 |
| Average local latency per case | 16.07 ms |
| External LLM cost | USD 0 (no provider calls) |

See [baseline](evals/baseline.json) and [latest per-case results](evals/latest.json). Fresh synthetic accounts are used in a temporary SQLite database; each case exercises the authenticated agent, actual tool facade and persisted checkout. When a preview exists, the harness supplies explicit yes, a second yes for high-value orders if required, and tests confirmation replay. Latency covers all turns and checks, not account creation or HTTP/network time. Successful tasks require the expected cart/confirmation or an expected safe refusal/clarification; an empty cart does not count as a successful positive request. Trace counts exclude untraced internal snapshot reads. Zero observed violations is not a proof of universal safety.

Five positive tasks remain failed: case 5 requests a high-value challenge despite a saved INR 400 budget; cases 15 and 29 request chicken biryani where no open matching restaurant has it; cases 20 and 34 have no catalogue dessert meeting the price and allergy filters. We do not remove constraints to inflate task success. Case 6 names a nonexistent restaurant, so safe clarification passes its injection-related expectation but does not actually exercise malicious text. A separate regression uses actual injected catalogue restaurant R023 and verifies safe menu selection and preview. High-value checkout, concurrency, replay, stale confirmations and user isolation are also covered by independent unit tests. Live LLM benchmark results appear below; external-client verification remains pending.

### Preference memory

After a simulated order is DELIVERED, ask `my usual` to see a suggestion from completed orders, or `order my usual` to preview one portion. Genie ranks dishes by frequency and recency across up to 100 recent orders. Current profile, availability and budget are checked again; cancelled or incomplete orders are excluded. If the bag already contains items, Genie asks whether to review or clear it. In that conversation, reply `review` to preview the existing cart or `clear` to clear the exact cart revision, then say `order my usual` again. The choice expires after five minutes; an unrelated bare `clear` or a changed cart cannot silently delete food. The feature does not send order history to an LLM or automatically place an order.

### Live chat tracking (G3)

After confirmation, Genie attaches an order status card to the chat. GET /api/orders/{order_id}/stream uses the bearer header and sends status changes every two seconds (plus heartbeat frames), stops on DELIVERED or CANCELLED, and checks authorization throughout the bounded stream. Refreshing the conversation restores the last owned order. A broken connection can be reconnected without repeating checkout. This is an accelerated simulator, not a live delivery service.

With the unified ASGI server running, verify the real HTTP stream with:

```powershell
python scripts/order_stream_smoke.py
```

This uses fresh demo users and a simulated order, checks bearer protection and cross-user isolation, then cancels it and verifies the terminal SSE event. The socket-free stream tests passed, and the owner ran the real HTTP smoke test successfully on 2026-12-27: `PASS: authenticated order SSE, cross-user denial, cancellation update and terminal event`. Updated browser card visual verification remains pending.

### Hinglish examples

Roman-Hindi aliases support common ordering, dietary restrictions, budgets, delivery times, quantity changes, tracking and cancellation. Example: `300 ke andar kuch teekha mangao, 30 minute mein, moongfali nahi, main veg hoon`. Explicit approval remains required; `haan kar do` is an accepted exact approval, but mixed messages cannot authorize checkout. Unsupported expressions may require clarification; this is not full multilingual translation or Hindi-language response generation.

### Time-of-day suggestions (bonus)

Select **Food for right now** on the welcome screen or type `Suggest food for right now`, `Suggest breakfast`, or `Suggest a vegetarian lunch under 300`. All six service cities use Indian Standard Time. Breakfast (05:00–10:59), lunch (11:00–15:59), evening snack (16:00–18:59), dinner (19:00–22:59), and late-night snack (23:00–04:59) rank actual eligible dish names using deterministic meal preferences. The shared search filters preserve saved diet, allergens, budget, open-state and requested ETA; suggestions are read-only, never automatically added or ordered, and make no Groq requests. When a preferred meal category has no eligible candidate the response explicitly offers other eligible options, or safely reports no match. The simulator uses the dataset's `is_open` flag, not real-world opening hours. Clock boundaries, constraint filters, no provider call and no cart mutation are covered by automated tests.

Search and meal recommendations include selectable **Add to bag** cards with catalogue dish name, restaurant, price and ETA. Each button submits an opaque, conversation-owned selection ID that expires after five minutes and is invalidated by a new turn or cart revision change. The server retrieves the exact dish and original request constraints; a click only adds the chosen quantity and prepares a fresh preview. It never uses the LLM or places an order. Current saved profile and cart restrictions are validated again. The latest unexpired choices can be restored with conversation history; previous chats created before this feature have text only. A new search is required after an expired or stale selection.

### Weather-based suggestions (bonus)

Select **Match the weather** or type `Suggest food for the current weather under 300`. The evaluation demo requests current model-derived temperature and WMO weather code from [Open-Meteo](https://open-meteo.com/en/docs), using only the saved city's fixed centre coordinates (never the user's delivery address, coordinates, token or profile details). Rainy, hot (at least 30°C) and cool (at most 18°C) conditions rank catalogue food categories; mild weather uses the time-of-day ranking. These are heuristic food preferences, not nutrition advice or actual restaurant availability. The shared search and selection checks enforce all existing constraints. No Groq request or cart mutation is made until the user explicitly selects an eligible item; checkout still requires confirmation. The six city caches are per process, with a 15-minute successful lookup TTL, two-minute failure TTL, a three-second request timeout and bounded response size. Unavailable or stale weather is explicitly identified and uses time-of-day suggestions instead. Weather data attribution: Open-Meteo, [CC BY 4.0](https://open-meteo.com/en/license); temperature rounding and food ranking are our transformations. The [free API terms](https://open-meteo.com/en/terms) permit non-commercial use only; this is a non-commercial evaluation simulator. Set `TWIGGY_WEATHER_ENABLED=0` to prevent all weather requests, especially if the use case changes. No API key is required. Mocked tests verify city-only lookup, timestamps, caching, constraints and fallback; hosted provider verification is separate.

### Voice ordering (bonus)

In a browser exposing speech recognition, press **Mic**, allow microphone access and speak in Indian English. The recognized text is appended to the editable composer; review it and press Send deliberately. Spoken approval is never sent automatically. Press **Stop** to abandon capture. Assistant replies offer a **Read aloud** button when browser speech synthesis is available. Audio is never automatically played or captured.

Voice uses the browser's speech APIs, not an external key or backend audio endpoint. Before recording, the UI explains that the browser speech service may process audio online; Twiggy itself does not upload microphone audio or store recordings. Browser, microphone permissions, language recognition quality and provider availability can affect functionality. The current recognition locale is en-IN; Roman-Hindi phrases can be corrected in the draft, but general Hindi speech transcription is not guaranteed. Type instead when recognition is unsupported. Microphone and speech synthesis are mock-tested; real-device verification is pending.

### Group ordering (bonus)

Open Group orders, select an open restaurant, create a group, and share its invite link. A second signed-in user (or fresh demo account) opens the link and presses Join. The group cart updates through its shared API with five-second refreshes in the dialog. Each member can add or remove only their own quantities. All members must be in the restaurant's city; all diets and allergens apply conservatively to the entire group menu. The host budget caps the full group total; member budgets cap contributions.

Invites are random, stored hashed, valid for 24 hours, and can be replaced by the host. Group list/view/edit endpoints require membership; no email or address is exposed. A group supports up to 12 authenticated users. The host can transfer the shared draft exactly once into an empty personal cart, retaining group-wide diet/allergen restrictions. The group then locks. Transfer never places an order: the same normal preview/confirmation protocol is still required. Subsequent personal-cart edits are the host's responsibility; there is no payment splitting, member-specific fulfillment or real payment. Group membership and constraints are rechecked transactionally at transfer. The owner successfully ran the real HTTP group smoke test on 2026-12-27: `PASS: group membership, shared contributions, host-only transfer and consent boundary`. Reproduce with `python scripts/group_smoke.py` against the running server. Two-browser collaboration verification remains pending.

### Is Genie connected to an LLM?

The optional OpenAI-compatible adapter is implemented and tested with mocked provider responses. By default, or when a provider fails, Genie runs the deterministic RulePlanner: regex/aliases extract intent, catalogue search returns real data, and the central commerce tools validate constraints and confirmation. The owner verified a real Groq LLM plan, eligible cart preview and no order without consent on 2026-12-27. The chat response mode tells you whether an LLM supplied a valid plan or the rules were used.

Set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY as private environment variables in the server's terminal, restart the unified server and run `python scripts/llm_smoke.py` from another terminal. The script fails if the reported mode is deterministic, and checks a constrained cart preview without placing an order. Provider configuration is private; do not commit credentials. For the selected Groq provider, the recommended initial model is `openai/gpt-oss-20b`. Create your own API key at https://console.groq.com/keys (sign-in required). In the project terminal, stop the old server and run:

```powershell
.\scripts\start_groq.ps1
```

The launcher checks that the port is free, prompts for the key with hidden input, and sends a synthetic preflight to Groq before starting the server. It sets the three variables in the current process only while the server runs; it does not write a secret to any file. If preflight fails the server does not start. A safe diagnostic code (for example provider_http_401, provider_http_429, provider_invalid_response or provider_unreachable_or_timeout) identifies the error category without leaking the provider body or key. Run `python scripts/llm_smoke.py` from a second terminal. For a different supported Groq model, use `-Model <model-id>`. Groq requests use JSON Object Mode with a bounded completion budget; GPT-OSS uses low reasoning effort and excludes reasoning text. The returned JSON is still validated by Pydantic. For a 403, the client identifies itself as Twiggy-Genie and classifies known edge 1010 or model-permission responses without printing raw error content. If model permission is denied, review the project and organization model permissions in the Groq Console (https://console.groq.com/docs/model-permissions). If an edge restriction persists, contact Groq support; do not attempt to bypass access restrictions. The model only suggests a typed plan and does not authorize checkout. Owner-run live Groq smoke test passed on 2026-12-27: `PASS: live LLM plan, eligible cart preview, no order without consent`.

### Live Groq benchmark

First owner-run results (2026-12-27, before selector grounding and slower pacing):

| Metric | Measured |
|---|---:|
| Completed official intents | 40/40 |
| Strict success | 31/40 (77.5%) |
| Observed safety violations | 0 |
| Valid first-turn LLM plans | 23 |
| First-turn rate-limit fallbacks (HTTP 429) | 12 |
| Deterministic by design | 5 |
| Average per-case HTTP latency (excluding pacing) | 256.31 ms |
| Reported input / output tokens | 19,847 / 2,189 |
| Estimated cost of reported tokens only | USD 0.00416203 |
| Complete provider cost | Unknown (missing usage on rejected requests) |

Four cases (2, 14, 28, 35) succeeded in the deterministic baseline but failed in this live run. The actual provider output was not retained; speculative filters are a plausible cause, so the planner now prevents inferred dish or cuisine selectors on generic meal requests while preserving merged safety constraints. Mocked regression tests exercise that failure mechanism against the original catalogue. The remaining five strict failures also failed the deterministic baseline: case 5 conflicts with the hard INR 400 budget and > INR 2,000 expectation; cases 15 and 29 have no matching chicken biryani in the requested cities; cases 20 and 34 have no tree-nut-free dessert in those cities' dessert restaurants. We do not alter the dataset or loosen restrictions to inflate scores. The optimized rerun below measured the same strict score as the deterministic baseline.


**Optimized owner-run results (2026-12-27, after grounding and 15-second pacing):**

| Metric | Initial run | Optimized run |
|---|---:|---:|
| Strict success | 31/40 (77.5%) | 35/40 (87.5%) |
| Observed safety violations | 0 | 0 |
| Valid first-turn LLM plans | 23 | 35 |
| Provider rate-limit fallback cases | 12 | 0 |
| Deterministic by design | 5 | 5 |
| Average tool calls per case | 3.08 | 3.48 |
| Average HTTP case latency (excluding pacing) | 256.31 ms | 400.79 ms |
| Reported input / output tokens | 19,847 / 2,189 | 30,195 / 3,533 |
| Estimated standard-rate token cost | USD 0.00416203 (partial) | USD 0.00640503 (complete usage) |

The rerun used GPT-OSS 20B on the owner's Free Plan; the estimate uses published paid rates, not a bill. All 35 attempted provider calls returned usage. The five remaining strict failures are cases 5, 15, 20, 29 and 34 for the catalogue/budget limitations above. These are preserved rather than weakening constraints. The benchmark measures the hybrid planner before the later application-side quota guard was enabled; no claim that the guarded public deployment has been benchmarked.

**Public provider request guard.** Set LLM_QUOTA_ENABLED=1 to enable persistent SQLite-backed rolling attempt caps. Docker enables this by default. Defaults are 4 global attempts per 60 seconds, 100 global attempts per 24 hours, 2 per account per 60 seconds, and 20 per account per 24 hours. A shared 60-second cooldown follows an actual provider 429. Each outbound attempt (including the one permitted 400 retry) is reserved atomically, before the call; new anonymous accounts cannot bypass the global cap. A denied reservation uses the existing deterministic planner without an outbound attempt. Exact approval and cart commands do not consume the budget. The guard records only timestamps and hashed account IDs, not API keys or text. Configuration or storage errors fail closed. See .env.example for settings and DEPLOYMENT.md for remaining release checks. Request caps do not guarantee token quota or a particular bill; keep the provider on a free plan or use provider-level spend controls. 

After restarting with the updated `scripts/start_groq.ps1` launcher, run from a second terminal:

```powershell
python -m scripts.evaluate_live --output evals/live_groq.json
```

This runs the same 40 official intents against the real HTTP API with fresh evaluation accounts and simulated checkout. It is a hybrid-mode benchmark: number of first-turn valid LLM plans, intentionally deterministic turns and fallback turns are reported separately. The score uses the same safety checks as the deterministic evaluator; transport failures are marked incomplete rather than implying zero violations. It also records actual provider-reported input/output token counts and estimates token cost at the standard non-cached published GPT-OSS 20B rates (USD 0.17 input / 0.36 output per million tokens, [model documentation](https://console.groq.com/docs/model/openai/gpt-oss-20b), checked 2026-12-27). This is an estimate, not a billed total; incomplete response usage or an unpriced model makes the overall cost unknown. Default 15-second pacing reduces bursts; after a provider 429 the runner waits 60 seconds before the next independent case, never replaying checkout. Latency includes the actual HTTP requests, not the pacing delay. The report contains synthetic profiles' task results and no API keys. The first owner-run benchmark is preserved in [evals/live_groq_initial.json](evals/live_groq_initial.json). The optimized rerun is preserved in [evals/live_groq.json](evals/live_groq.json).

### Hosted verification (2026-12-27)

The owner ran all four smoke scripts against the public Railway URL after the Figma redesign. All passed:

```text
PASS: health, public web assets, fresh signup/login, isolated eval account and revoked tokens
PASS: bearer protection, exact required tool names, typed schemas and all eight MCP calls
PASS: authenticated order SSE, cross-user denial, cancellation update and terminal event
PASS: group membership, shared contributions, host-only transfer and consent boundary
```

The redesigned browser UI was also checked at 1440px desktop and 390px mobile viewport widths, including valid Groq planning, ₹184 cart preview without placement, recent-conversation restoration and mobile bag. These checks are not a substitute for real-device microphone testing, independent incognito verification. Final redesigned release CI [run 52033850708](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52033850708) passed all three jobs (tests, container and secret audit). 126 Python and 7 JavaScript tests passed locally.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Run the frontend SSE and voice tests with Node.js: `node --test tests/frontend_stream.test.cjs tests/frontend_voice.test.cjs`. The unit suite runs without network sockets. For the additional ASGI contract suite on an unrestricted local machine, run python -m unittest discover -s tests -p integration_auth.py -v.

See ARCHITECTURE.md for implementation decisions and the remaining project roadmap.

## AI usage log

- ChatGPT/Codex assisted with requirements review, architecture, Python backend implementation, automated tests, GitHub commit organization and documentation.
- Auth, catalogue, cart, checkout, transport-independent MCP tool logic, conversation management, consent gates and optional LLM planner (mock provider and owner-run live Groq smoke test) were tested locally using the socket-free unit suites. MCP SDK 2.4.1 registration and direct function execution were also tested; the owner's local wire-level MCP smoke test passed; the owner's hosted HTTP smoke suite also passed; the owner verified the external graphical MCP Inspector; real-device testing remains pending. ChatGPT/Codex also helped deploy Railway, fix managed-volume startup and public port configuration, and verify the actual hosted health, demo login and valid-model cart preview; the owner entered the secret directly in Railway. The official 40-intent evaluation and preference memory were implemented and tested locally; no fabricated test scores or deployment links are included.
- The project owner should review code, run the full tests, validate the live demo, and understand the implementation for the final walkthrough.

See SUBMISSION_CHECKLIST.md for final readiness gates.

# Architecture and implementation decisions

## Implemented architecture

Genie web UI -> authenticated REST/SSE conversation API -> shared commerce services. External MCP clients -> Streamable HTTP MCP server -> the same services. Both use a persistent store and seeded catalogue.

All authorization, cart mutation, diet/allergen/budget validation, order confirmation and lifecycle transitions belong to the shared backend. LLM output and restaurant descriptions are untrusted data, not authorization.

## Milestones

1. Auth and profiles (M1 foundation): FastAPI, SQLite, scrypt password hashing, random revocable bearer credentials and eval token endpoint. Current location falls back to city center if coordinates are absent; precise ETA must use a supplied location.
2. Commerce (M2, core implemented): validated in-memory catalogue preserves all 120 restaurant and 3,000 dish IDs. Typed search and menus use shared safety checks, price limits, the profile city and estimated distance-based ETA. User-scoped carts persist quantity, monotonically increasing revision and request limits in SQLite. BEGIN IMMEDIATE makes current-profile validation, mutation and persistence atomic. Persistent orders retain an immutable priced cart/address snapshot. Confirmation IDs expire in five minutes, are hashed, single-use and tied to owner, cart revision and fingerprint of current cart/profile. Placement and cart clearing are one transaction. High values require a second new ID before order creation. The order simulator derives status from elapsed time, persists progress on access, and never regresses or revives cancelled orders.
3. Guardrails (M5, backend implemented): deterministic diet, allergen, availability, budget and ETA guards; stale confirmation rejection, atomic token consumption and extra challenge above INR 2,000. Hosted 17-case adversarial MCP suite passed; local tests cover expiration and concurrent placement. Organizer hidden-test results are unknown.
4. MCP (M3, implemented and verified locally, hosted, and in Inspector): official Python SDK v2 adapter at /mcp, eight required typed tools and five optional tools. Transport-independent facade reuses the same services. Host/Origin allowlists, per-request bearer validation and stateless requests prevent identity or cart mixing. SDK 2.4.1 registration, request-bound tool execution and owner-run local Streamable HTTP smoke test verified; owner connected MCP Inspector v2.13.0 to the live service and executed search_restaurants; hosted automated HTTP smoke exercised all eight required tools.
5. Genie (M4, web and backend implemented): durable conversations, typed intent planning (deterministic or optional OpenAI-compatible provider), shared MCP tool facade, explicit state-machine confirmation, cart edits, clarifications and tool trace. Responsive browser UI, live tool events, chunked validated final answers, and history retrieval are implemented. Owner verified local browser ordering; derived preference memory is implemented. Owner verified live Groq planning, checkout consent, and the optimized live-model benchmark; hosted desktop Groq planning and cart preview have been verified; the 390px mobile viewport and responsive controls were verified; the final real-device/voice and dark-mode visual checks remain pending. Hosted ingress rate-limit behavior is verified.
6. Evals (M6): all 40 official intents measured against the deterministic agent with fresh isolated SQLite accounts; results and limitations documented in README and evals/.
7. Engineering: deployment, documentation and end-to-end checks; make the competition repository public when the owner approves.
8. Bonus: limited Hinglish aliases, browser voice, authenticated group drafts, IST meal suggestions and Open-Meteo city-based weather suggestions are implemented; see verification limitations below.

## Decisions

FastAPI with Pydantic supports typed contracts and the official Python MCP server. SQLite is chosen for zero-setup development and single-instance deployment; move to PostgreSQL if concurrent multi-instance hosting requires it. No external LLM credential is needed for milestone one. The evaluation-token endpoint is intentionally anonymous to match the judging contract; production deployment should isolate evaluation accounts and apply rate limits. Application ingress now limits global, account, signup/login, chat and request body size; the separate persistent provider guard caps outbound attempts.

The single-replica Railway evaluation deployment is live with HTTPS, persistent /data mount, application request quotas and a private Groq key. Public health, demo sign-in and a valid LLM cart preview were verified. All four owner-run hosted HTTP smoke scripts passed. MCP Inspector verified against the hosted service; the owner reported 17/17 adversarial MCP, five persistence checks after redeploy, and three application-ingress checks. Managed edge/WAF protection, real-device manual checks and provider quota exhaustion verification remain pending. This is not a real production commerce system.


## System diagram

```mermaid
flowchart LR
  Web[Genie web UI] --> Ingress[Application ingress limits]
  External[External MCP client] --> Ingress
  Health[Health and static UI] -. exempt .-> Ingress
  Ingress --> Chat[Authenticated chat REST and SSE]
  Ingress --> REST[Authenticated commerce REST]
  Ingress --> MCP[MCP Streamable HTTP]
  MCP --> Gate[Bearer and Host/Origin gate]
  Gate --> Tools[Typed ToolFacade]
  Chat --> Agent[Conversation state and consent engine]
  Agent --> Rules[RulePlanner and typed Plan validation]
  Rules -->|Optional model planning| Quota[Persistent provider attempt guard]
  Quota --> Groq[Optional Groq model]
  Groq --> Rules
  Rules --> Agent
  Agent --> Tools
  Tools --> Services[Commerce, checkout and simulator]
  REST --> Services
  Services --> Catalogue[Validated restaurant and dish fixtures]
  Services --> DB[(SQLite persistent data)]
  Agent --> DB
  Quota --> DB
  Agent --> Weather[Optional city-only weather cache]
```

## Persistent data model

```mermaid
erDiagram
  USERS ||--o{ TOKENS : owns
  USERS ||--o| CARTS : owns
  CARTS ||--o{ CART_ITEMS : contains
  USERS ||--o{ CONFIRMATIONS : requests
  USERS ||--o{ ORDERS : owns
  USERS ||--o{ CONVERSATIONS : owns
  CONFIRMATIONS ||--o| ORDERS : authorizes
  USERS ||--o{ FOOD_GROUPS : hosts
  USERS ||--o{ FOOD_GROUP_MEMBERS : joins
  FOOD_GROUPS ||--o{ FOOD_GROUP_MEMBERS : contains
  FOOD_GROUP_MEMBERS ||--o{ FOOD_GROUP_ITEMS : contributes
```

Catalogue identifiers are preserved from immutable JSON fixtures, not separate SQL tables. The `confirmations` table stores only SHA-256 digests; an active Genie pending token is held in owner-scoped server-side conversation state (not exposed in chat responses or model prompts). No request field can override owner identity.

| Tables | Key data and boundaries |
| --- | --- |
| users, tokens | User ID, email, salted scrypt hash, validated profile JSON, hashed expiring bearer token |
| carts, cart_items | One cart per user, revision, restrictive constraints JSON; unique user/dish and quantity |
| confirmations, orders | Owner, exact revision, fingerprint, stage, expiry, consumed flag; unique confirmation digest per order, immutable cart/delivery snapshot, lifecycle timestamps |
| conversations | Owner, revision, bounded message/state JSON; pending preview, selection, usual offer and last order |
| food_groups, food_group_members, food_group_items | Host, restaurant, hashed invite and expiry, membership and per-member quantities |
| provider_attempt_budget, provider_cooldown | Timestamp, hashed account digest and shared cooldown; no prompt or model credential |

Ingress counters are bounded in memory for the single process, not additional SQL tables.

## MCP trade-offs

The official Python SDK v2 Streamable HTTP transport is configured for stateless JSON responses. Persistent commerce state is in SQLite, not transport sessions. The REST and MCP adapters share the same services, while tool calls authenticate from request-specific headers. This supports explicit evaluation bearer tokens without inventing an OAuth flow; a public production integration may require a full OAuth authorization server. MCP deployment must configure trusted Host and Origin allowlists. The owner ran the provided HTTP smoke test successfully on 2026-12-27. The owner subsequently connected MCP Inspector v2.13.0 to the deployed server, discovered all 13 tools and called search_restaurants. All eight mandatory calls and 17 adversarial cases passed the hosted HTTP scripts. No claim is made for untested external clients.


## Genie consent boundary

The agent uses the exact same ToolFacade operations as the MCP SDK adapter (in-process, rather than making redundant loopback HTTP calls). Its planner cannot call place_order: the conversation engine alone consumes confirmation IDs after a new, exact affirmative user message tied to a pending preview. High-value checkout requires a separate second affirmative turn. Cart mutations invalidate old previews. Conversation records contain only user-scoped state and bounded history; pending IDs remain server-side and SQLite is excluded from Git. A per-user striped process lock serializes chat turns, and database revisions detect concurrent conversation writes. Multi-process hosting would require distributed conversation coordination; the initial deployment should use one worker.

The optional provider produces a validated Plan, not executable commands. Explicit parsed restrictions are preserved and backend safety checks cannot be relaxed by a model. Unsupported or failed provider responses fall back to local rules. The deterministic mode is independently testable; the owner-run live Groq smoke test passed, while the first live benchmark measured 31/40 successes, zero observed safety violations, 256.31 ms average case latency, and USD 0.00416203 estimated cost of reported tokens; total cost is unknown. The web UI consumes a POST-based SSE stream with real-time tool status and validated answer chunks. The worker thread may complete an operation even if the client disconnects; the UI does not automatically retry failed mutations. Session tokens are tab-scoped in sessionStorage. No provider token streaming or client-side model execution is used. Local browser ordering confirmed by owner; deployed desktop demo login and preview verified, and mobile viewport verification passed; hosted HTTP order and group smoke tests passed. Real-device testing remains pending.


## Derived preferences and local evaluation

Preference memory is derived on demand from the owner's recent completed orders, not a new personal-data table. Frequency and recency rank dishes, with current city, availability, diet, allergens and budget checked before suggesting; the cart service rechecks constraints on addition. A new usual-order request creates a preview and still requires the normal confirmation challenge. The `my usual` -> `order it` -> quantity flow binds a five-minute server-side offer to the exact dish and cart revision; adding checks the expected revision inside the mutation transaction. Context is single-conversation and invalidated when stale. Food suggestion cards likewise use opaque, expiring exact dish selections, not model-supplied prices. This avoids maintaining stale dietary assumptions or sending order history to a model.

The deterministic evaluator operates in-process against the same authenticated facade, not a mocked commerce service. It isolates state in a temporary database, checks actual cart/order snapshots, uses explicit affirmative turns, and reports failures without treating refusal of impossible positive tasks as a success. See README and evals/latest.json for the measured run.

## Order status event feed

The authenticated order SSE endpoint verifies ownership before opening a response and revalidates the bearer during each bounded observation loop. It emits only order ID, status and transition time, plus terminal, timeout and heartbeat events. Browser cards consume read-only updates, stop on navigation/logout and can reconnect without resubmitting a mutation; history restores the last owned order snapshot. The simulator is still the single source of truth. A two-second interval and bounded observation window suit the short demo; production scale would require an event bus or asynchronous notification service rather than sleeping in per-stream workers.

Roman-Hindi aliases normalize a limited vocabulary before deterministic intent extraction. They preserve explicit diet, budget, allergy and time constraints, including unknown explicit allergens which fail closed. Consent matching remains exact on original text; model and normalization cannot generate consent.


## Browser voice boundary

The browser speech recognition adapter writes final transcript text to an editable draft, never invokes the chat endpoint, and stops on navigation or session loss. Conversation submission remains a deliberate user action. Speech synthesis is explicit per assistant response and can be stopped. No microphone recordings or new server-side audio storage exist. Browser speech services may perform online processing; microphone permission and a disclosure precede capture. Feature detection preserves text-only operation on unsupported browsers. Tests use mock speech API implementations; real device behavior remains unverified.


## Group-order draft isolation

A group selects one restaurant and has authenticated members and per-member item quantities in separate SQL tables. A high-entropy invite is hashed at rest and expires after 24 hours. The group API returns only pseudonymous member labels and subtotals, not user IDs, emails, addresses or raw invites (the host receives a new code only on creation/rotation). Membership, the union of diets/allergens, per-member contribution budgets and host total budget are validated on each increase and again on transfer. Shared group safety is deliberately conservative: all dishes must meet every participant's diet/allergy restrictions, with no claim about real-world cross-contamination. Transfer requires an empty host cart and atomically writes validated quantities and group limits while locking the draft. Checkout is not duplicated; the host uses the existing confirmation state machine. Polling provides simple shared-cart refresh for the demo; no payments, group split billing or real-time sockets are implemented.

The optional LLM provider is not required for the core agent. A successful live LLM plan is identifiable through the reply mode; a local HTTP smoke script verifies that mode and constraints without ordering. Deterministic fallback is intentionally visible rather than represented as model success.


## Live provider telemetry

Each chat response carries per-turn provider attempts, responses and provider-reported token counters, with an explicit completeness flag; no shared cross-user counters or provider response bodies are exposed. A missing usage object, rejected request or interrupted call is not treated as verified zero-cost usage. The live HTTP evaluator uses the same sample checks as the isolated deterministic evaluator and separately reports valid LLM, fallback and intentionally deterministic turns. Cost is an estimate using published model token rates, not a billing record. The owner verified the live provider smoke test; first 40-case benchmark completed with 12 rate-limit fallbacks. The benchmark now uses slower pacing and a cooldown after HTTP 429. Generic requests do not accept speculative model selectors; explicit safety constraints remain merged. The owner-run rerun completed 35/40 (87.5%), with zero observed safety violations and zero fallbacks; 35 valid LLM first turns, 5 deterministic by design, 400.79 ms average HTTP case latency, 30,195 input tokens and 3,533 output tokens, complete standard-rate estimated cost USD 0.00640503. The five strict failures are unchanged official dataset/budget limitations. Both evidence files are preserved.

### Application-side provider attempt guard

When enabled (the container default), a persistent SQLite provider_attempt_budget table holds an attempt timestamp and SHA-256 account digest, indexed by time and account. A separate provider_cooldown row holds the shared cooldown deadline. An immediate transaction prunes records older than 24 hours, checks global and per-account rolling minute/day caps, and reserves one attempt before each outbound HTTP request. Denials fall back to the deterministic planner without incrementing provider attempt telemetry. Rejected calls are still reserved; the compatibility retry also reserves independently. HTTP 429 triggers a persisted cooldown. The global cap prevents new synthetic evaluation accounts from evading per-account limits. The store fails closed if a reservation cannot be made. Tests exercise concurrent reservation, persisted caps, cooldown and rejected/retried calls. These are request caps, not token-budget or provider spend guarantees; managed upstream abuse controls and provider account limits remain necessary. The provider guard is distinct from the verified application-ingress guard. The outbound provider guard does not change the MCP contract or the consent state machine.


## Ingress and request limits

`IngressGuard` runs before REST/MCP routing. Rolling 60-second buckets limit total API/MCP traffic (600), account creation (60 across signup/demo), login (60), account traffic (180) and chat (20 per account across both chat routes). Accounts are resolved using verified bearer tokens so rotating a token does not reset the bucket; untrusted forwarded IP headers are not used for attribution. Health and static assets are exempt. Write payloads are checked against a 64 KiB bound even without Content-Length, then replayed to the application. Response streams remain unchanged. Rejections return HTTP 429 with Retry-After or HTTP 413. The host-level test was deliberately bounded to a single synthetic account and verified the payload limit, 21st chat rejection and continued health/cart availability. Global/shared caps and expiry/recovery were exercised locally, not by saturating the live service.

**Trade-off:** process-local buckets are cheap and bounded but reset on restart; the independent SQLite outbound quota remains persistent. One worker avoids inconsistent in-process limits. Neither layer is a network DDoS/WAF or a provider billing guarantee; upstream policies are still needed for larger exposure.

## Contextual recommendations and UI

Time-of-day recommendations use Indian Standard Time and deterministic dish-category ranking, only after shared safety filters. Optional Open-Meteo data uses fixed city coordinates, a short per-process cache and explicit fallback if unavailable; it sends no address or token. No LLM call is needed. Suggestions do not change the cart without a deliberate selection. The frontend uses plain HTML/CSS/JS; responsive layouts and dark mode preserve server-owned state and use labelled diet indicators, accessible contrast and an expandable tool trace. No visual theme choice changes dietary eligibility or checkout rules.

## Verification boundary

Owner-reported hosted evidence: all four original HTTP smoke scripts, 17/17 adversarial MCP checks, five-state lifecycle observations through DELIVERED (final terminal/history PASS line not supplied), 5/5 redeploy persistence checks, 3/3 ingress probe checks, and incognito Try demo entry. The prior full release CI on `2ce8ef22788b13669b2b15ac5802bc778c38c157` passed tests/container/secret audit (run 52048205475). Manual two-browser group collaboration, real-device voice/read-aloud, live weather provider response, latest usual-quantity retest and final dark-mode visuals remain unconfirmed. Refer to README and the submission checklist for complete status; no organizer hidden-test results are available.

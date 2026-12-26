# Architecture and implementation roadmap

## Target architecture

Genie web UI and external MCP clients -> Streamable HTTP MCP server -> shared Commerce service -> persistent store and seeded catalogue.

All authorization, cart mutation, diet/allergen/budget validation, order confirmation and lifecycle transitions belong to the shared backend. LLM output and restaurant descriptions are untrusted data, not authorization.

## Milestones

1. Auth and profiles (M1 foundation): FastAPI, SQLite, scrypt password hashing, random revocable bearer credentials and eval token endpoint. Current location falls back to city center if coordinates are absent; precise ETA must use a supplied location.
2. Commerce (M2, in progress): validated in-memory catalogue preserves all 120 restaurant and 3,000 dish IDs. Typed search and menus use shared safety checks, price limits, the profile city and estimated distance-based ETA. User-scoped carts persist quantity, monotonically increasing revision and request limits in SQLite. BEGIN IMMEDIATE makes current-profile validation, mutation and persistence atomic. The next milestone implements order placement, confirmation binding, simulation and cancellation.
3. Guardrails (M5): enforce diet, allergens, restaurant availability and budget at every mutation and placement; replace stale confirmations after cart/profile edits; unlock orders exceeding INR 2,000 only with additional explicit confirmation.
4. MCP (M3): official SDK, Streamable HTTP at /mcp, eight required typed tools, per-user bearer authentication and real-client test.
5. Genie (M4, G1-G3): streaming multi-turn agent, clarifying questions, visible tool trace, live cart and order tracking. Reuse MCP tools rather than reimplementing business rules.
6. Evals (M6): at least 25 prescribed intents end to end; publish actual success, violations, average tool calls, latency and cost.
7. Engineering: deployment, documentation and end-to-end checks; make the competition repository public when the owner approves.
8. Bonus: Hinglish, voice and group ordering after mandatory features are verified.

## Decisions

FastAPI with Pydantic supports typed contracts and the future Python MCP server. SQLite is chosen for zero-setup development and single-instance deployment; move to PostgreSQL if concurrent multi-instance hosting requires it. No external LLM credential is needed for milestone one. The evaluation-token endpoint is intentionally anonymous to match the judging contract; production deployment should isolate evaluation accounts and apply rate limits.

Current scope excludes orders, final checkout guardrails, MCP, the LLM agent and production deployment. They will be implemented and tested in later milestones rather than represented as complete.

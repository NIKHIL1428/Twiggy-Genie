# Submission readiness checklist

Track these before submitting India AI Open Round 2. Do not mark an item complete until verified.

- [ ] Repository is public and was created after the brief unlocked. Verify the creation timestamp against the official unlock time; currently private.
- [x] Full reachable-history and current-checkout secret audit passed on commit c484a6f525af44aba2744894fc079ddb0f707574 (run 52028628051): 83 commits, 222 unique blobs, zero custom and Gitleaks findings.
- [x] Repeat reachable-history and checkout audit passed on commit c93ec74c24f034ee358d8655fcccbc2c3ede1045 (run 52036898360): 95 reachable commits, 253 unique blobs, zero custom findings and zero Gitleaks git/dir findings; tests and container jobs also passed.
- [ ] Recheck the final release revision after documentation updates and review redistribution/metadata permissions before making the repo public.
- [x] GitHub Actions run 52027963940 passed: image build, HTTP deployment/MCP/order/group checks, SQLite restart persistence (2026-12-27).
- [x] Public Railway URL and health, fresh demo sign-in, and unconfirmed cart preview verified: https://twiggy-genie-production-3d654f98.up.railway.app/.
- [x] Owner confirmed the public live link loads and Try Demo works in an incognito window on 2026-12-27. Full checkout/tracking in incognito was not exercised; hosted automated smoke tests cover the order flow.
- [ ] Verify ingress-level abuse controls and monitor the provider Free Plan quota; persistent application-side attempt caps are enabled on Railway.
- [x] README.md includes setup, .env.example, tested demo sign-in/signup method, feature status and an AI usage log.
- [x] ARCHITECTURE.md includes system diagram, data model and trade-offs.
- [x] Required endpoints and tool names kept exactly: POST /api/eval/token, /mcp; search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.
- [x] Owner-run local Streamable HTTP smoke test: bearer protection, exact required names, typed schemas and all eight calls passed on 2026-12-27.
- [x] Owner-run hosted deployment, MCP, order SSE and group HTTP smoke suite passed on 2026-12-27.
- [x] Redesigned release CI run 52033850708 passed tests, container and secret-audit jobs; 133 local automated tests passed.
- [x] Owner verified MCP Inspector v2.13.0 against hosted `/mcp` on 2026-12-27: authenticated Streamable HTTP, protocol 2025-11-25, 13 tools discovered, and `search_restaurants` returned three seeded restaurants for a vegetarian Bengaluru evaluation profile. All eight required tools were separately exercised by the hosted smoke suite.
- [x] All 40 official sample intents evaluated through the deterministic agent and tools in process; actual results, failures, latency, costs and limitations documented.
- [x] Owner confirmed local browser ordering works; redesigned public desktop and 390px mobile viewport, valid Groq preview and bag controls verified. Real device verification remains pending.
- [x] Owner-run HTTP order SSE smoke test: bearer protection, cross-user denial, cancellation update and terminal event passed on 2026-12-27.
- [ ] Verify voice input, manual read aloud and live tracking card on a real browser/device.
- [x] Owner-run real HTTP group smoke test passed on 2026-12-27: membership, shared contributions, host-only transfer and consent boundary.
- [ ] Verify group collaboration in two browser sessions.
- [x] Owner configured private Groq credentials and passed live LLM smoke test on 2026-12-27: valid plan, eligible preview, no order without consent.
- [x] Owner-run initial 40-case live Groq benchmark documented: 31/40, zero observed violations, 12 rate-limit fallbacks.
- [x] Owner-run optimized live Groq benchmark: 35/40 (87.5%), zero observed violations, zero rate-limit fallbacks; complete report preserved.
- [x] Persistent application-side global and per-account outbound request guard implemented and unit-tested.
- [x] Hosted provider smoke test with the attempt guard configured: valid AI model plan, eligible ₹184 preview, and no order placed without consent.
- [ ] Verify hosted quota exhaustion/fallback and persistence across redeployment independently, without consuming unnecessary free-provider requests.
- [ ] Verify that unsafe orders, replayed confirmations, simultaneous checkout, cross-user access and injected descriptions never result in unwanted orders.
- [ ] Verify all documented features and final environment configuration on the live deployment.

The live evaluation deployment is available. Repository visibility changes must wait for the final secret audit, unlock timestamp verification and owner review.

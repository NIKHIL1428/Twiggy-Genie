# Submission readiness checklist

Track these before submitting India AI Open Round 2. Do not mark an item complete until verified.

- [ ] Repository is public and was created after the brief unlocked. Verify the creation timestamp against the official unlock time; currently private.
- [x] Full reachable-history and current-checkout secret audit passed on commit c484a6f525af44aba2744894fc079ddb0f707574 (run 52028628051): 83 commits, 222 unique blobs, zero custom and Gitleaks findings.
- [ ] Recheck the audit on the final release commit and review redistribution/metadata permissions before making the repo public.
- [x] GitHub Actions run 52027963940 passed: image build, HTTP deployment/MCP/order/group checks, SQLite restart persistence (2026-12-27).
- [ ] Live link works in an incognito window. Deploy, then verify anonymous entry, test login and user flow.
- [ ] Verify provider abuse controls before enabling a private LLM key on a public deployment.
- [ ] README.md includes setup, .env.example, tested logins, feature status and an accurate AI usage log.
- [ ] ARCHITECTURE.md includes system diagram, data model and trade-offs.
- [ ] Required endpoints and tool names kept exactly: POST /api/eval/token, /mcp; search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.
- [x] Owner-run local Streamable HTTP smoke test: bearer protection, exact required names, typed schemas and all eight calls passed on 2026-12-27.
- [ ] Verify a real external MCP client (Inspector, Claude Desktop or Cursor) on the final deployment.
- [x] All 40 official sample intents evaluated through the deterministic agent and tools in process; actual results, failures, latency, costs and limitations documented.
- [x] Owner confirmed local browser ordering works (deployment and mobile checks remain pending).
- [x] Owner-run HTTP order SSE smoke test: bearer protection, cross-user denial, cancellation update and terminal event passed on 2026-12-27.
- [ ] Verify voice input, manual read aloud and live tracking card on a real browser/device.
- [x] Owner-run real HTTP group smoke test passed on 2026-12-27: membership, shared contributions, host-only transfer and consent boundary.
- [ ] Verify group collaboration in two browser sessions.
- [x] Owner configured private Groq credentials and passed live LLM smoke test on 2026-12-27: valid plan, eligible preview, no order without consent.
- [x] Owner-run initial 40-case live Groq benchmark documented: 31/40, zero observed violations, 12 rate-limit fallbacks.
- [x] Owner-run optimized live Groq benchmark: 35/40 (87.5%), zero observed violations, zero rate-limit fallbacks; complete report preserved.
- [x] Persistent application-side global and per-account outbound request guard implemented and unit-tested.
- [ ] Verify the guarded provider mode on the hosted deployment before enabling public key access.
- [ ] Verify that unsafe orders, replayed confirmations, simultaneous checkout, cross-user access and injected descriptions never result in unwanted orders.
- [ ] Verify all documented features and final environment configuration on the live deployment.

Repository visibility changes and public deployment should happen at final submission preparation after the secret audit and owner review, not before.

# Submission readiness checklist

Track these before submitting India AI Open Round 2. Do not mark an item complete until verified.

- [ ] Repository is public and was created after the brief unlocked. Verify the creation timestamp against the official unlock time; currently private.
- [ ] No secrets in the repo or its history. Run a full tracked-file and historical secret scan before making public.
- [ ] Live link works in an incognito window. Deploy, then verify anonymous entry, test login and user flow.
- [ ] README.md includes setup, .env.example, tested logins, feature status and an accurate AI usage log.
- [ ] ARCHITECTURE.md includes system diagram, data model and trade-offs.
- [ ] Required endpoints and tool names kept exactly: POST /api/eval/token, /mcp; search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.
- [ ] Real MCP client handshake, tool schema listing and all required calls verified with a bearer token.
- [ ] At least 25 sample intents evaluated end to end; publish actual success, violations, calls, latency and cost.
- [ ] Verify that unsafe orders, replayed confirmations, simultaneous checkout, cross-user access and injected descriptions never result in unwanted orders.
- [ ] Verify all documented features and final environment configuration on the live deployment.

Repository visibility changes and public deployment should happen at final submission preparation after the secret audit and owner review, not before.

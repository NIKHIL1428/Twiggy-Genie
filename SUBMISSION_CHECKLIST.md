# Final submission readiness checklist

Evidence recorded on 2026-12-27 for India AI Open Round 2. Checkmarks mean the specified verification was reported by the owner or independently inspected in CI, not that every hidden evaluation test has passed.

## Mandatory implementation and verification

- [x] M1: persistent auth, saved profile, user-scoped carts/orders. Hosted signup/login/eval isolation/revocation smoke passed.
- [x] M2: search filters, menu, ETA, carts and simulated order lifecycle implemented. Hosted commerce/MCP smoke passed; all five SSE stages observed through DELIVERED (75.2s). Cancellation terminal event separately passed.
- [x] M3: exact required endpoint `POST /api/eval/token` and `/mcp`; eight tool names retained: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Inputs/outputs typed, per-request bearer authorization and expiring confirmation boundary. Hosted wire smoke passed all eight.
- [x] Real MCP Inspector v2.13.0 authenticated using Streamable HTTP, protocol 2025-11-25, 13 tools discovered and `search_restaurants` exercised live. Other seven mandatory calls exercised by hosted HTTP script, not individually in Inspector.
- [x] M4: typed Groq/deterministic intent planner and consent state machine; owner verified live Groq preview with no order, and hosted exact confirmation phrase after fix. Local tests cover multi-turn edits and constraints. Existing-order lookup regression fix: 176 Python + 17 JavaScript tests passed; hosted retest pending.
- [x] M5: 17/17 hosted adversarial checks passed (diet/allergen, closed restaurant, budget/unsafe swap, owner isolation, invalid/stale/replayed confirmations, high-value second challenge, injected R023 description excluded, revocation). Local tests cover expiry and concurrent checkout. Organizer hidden-test results remain unknown.
- [x] M6: 40 official deterministic cases and 40 live hybrid cases evaluated. Strict optimized live result 35/40 (87.5%), zero observed constraint violations, 3.48 average tools, 400.79 ms average HTTP latency, USD 0.00640503 estimated standard-rate token cost. Five strict failures documented; no claim about actual billed total. Prior live result 31/40 and rate-limited fallbacks preserved. See README and `evals/`. Latest offline rerun: 35/40, zero violations; separate catalogue audit verifies all five exact misses, three explicit alternative previews/declines and two safe no-match responses without provider calls. See `evals/failure_audit.json`.

## Bonus / optional verification

- [x] G1: live tool trace and validated answer chunks; expandable collapsed activity. Not raw LLM token streaming.
- [x] G2: preference memory implemented and unit-tested; owner observed exact remembered dish in hosted chat. Safe contextual clear/review and quantity flow implemented.
- [x] Independent hosted retest: after delivery and a new conversation, `my usual` recalled the exact dish, `order it` asked portions, `3` previewed three portions at ₹276, decline placed no second order, and contextual `clear` emptied the cart (2026-12-27).
- [x] G3: authenticated SSE cancellation/terminal and all five delivery stages observed; stored order history verified by persistence probe.
- [x] Independent hosted browser observed all five live tracking-card stages through Delivered without page refresh; stored order history showed the original DELIVERED order. The original lifecycle script's final PASS line was not separately supplied.
- [x] Time-of-day suggestions implemented; owner screenshot showed hosted breakfast suggestions. Clickable suggestion cards implemented.
- [x] Weather suggestions implemented with Open-Meteo and cache/fallback unit tests.
- [x] Hosted browser displayed actual Open-Meteo response, attribution, eligible vegetarian picks under ₹300 and an empty bag (2026-12-27; synthetic demo).
- [x] Owner's final hosted `python -m scripts.weather_smoke --base https://twiggy-genie-production-3d654f98.up.railway.app` passed diet, allergens, budget, ETA and consent with zero LLM calls, plus live Bengaluru Open-Meteo response (22 C, mild) and attribution.
- [x] Hinglish aliases and browser speech recognition/read-aloud implemented and mock-tested.
- [x] Owner confirmed actual microphone speech recognition worked on a real device (27 Dec).
- [ ] Separately confirm audible read-aloud on a supported device/browser.
- [x] Group orders implemented; hosted HTTP membership, contribution, host transfer and consent boundary passed.
- [x] Hosted group collaboration verified in two fresh independent browser sessions: invite/join, ₹187 each, ₹374 synchronized total, host-only transfer, locked group, isolated personal bag, preview/decline and empty order history (2026-12-27).
- [x] Responsive desktop/390px mobile viewport checked; dark semantic palette contrast and labelled diet indicators locally tested.
- [x] Hosted responsive visual review at 1440×900 light/dark, 390×844 dark and 360×800 light: readable vegetarian icons, prices, suggestion cards, preview/decline and mobile bag.
- [x] Hosted mobile drawer retest on refreshed release `88aff83` at 653px: modal semantics, inert background, Close bag focus, Tab containment and Escape restoring opener/removing inert passed. Physical-device and non-vegetarian/egg icon visual checks remain separate.

## Deployment and engineering

- [x] Public Railway link and `/health`, fresh demo signin and valid Groq preview without order verified: https://twiggy-genie-production-3d654f98.up.railway.app/.
- [x] Owner confirmed incognito entry and Try demo on 2026-12-27. Full incognito checkout/tracking remains pending; hosted automated order coverage exists.
- [x] All four original hosted HTTP smoke scripts passed (deployment, MCP, order stream, groups).
- [x] Five hosted persistence assertions after operator-confirmed Railway redeployment passed: same old session/profile, fresh login identity, cart contents/amount/revision, conversation/order association and immutable order snapshot.
- [x] Three hosted application ingress probe checks passed: oversized body 413, 21st deterministic chat 429 with Retry-After, health/cart still available. Global/signup/login/expiry controls covered locally, not by saturating public service.
- [x] Persistent outbound provider attempt guard implemented and unit-tested. Enabled on Railway, owner reported Groq Free Plan and valid model preview. The daily/minute caps and cooldown are not guarantees of token spend.
- [ ] Managed edge/WAF abuse controls and live provider quota exhaustion/fallback verification; not required to consume more free-provider requests merely to prove exhaustion. Document these limitations.
- [x] Verified CI run [52090314296](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52090314296) at `88aff835bf0df049bf21f8ba3b5e75dc84dce53a`: tests, container and secret audit succeeded. 172 Python + 17 JavaScript local tests passed. Railway active release matched; public health and fresh demo weather-to-preview/decline, empty order history and logout verified. Owner subsequently reran hosted deployment/auth, all 17 adversarial MCP checks and weather smoke successfully.
- [x] README setup, `.env.example`, isolated test login instructions, exact contracts, feature status, actual eval metrics, limitations and AI usage log updated.
- [x] ARCHITECTURE.md contains system diagram, data model, trust boundaries, consent flow and trade-offs; DEPLOYMENT.md and SECURITY.md updated with evidence.

## Publication and final submission gates

- [x] Historical full-history/checkout secret audit at `c484a6f525af44aba2744894fc079ddb0f707574` (run 52028628051): 83 reachable commits, 222 blobs, zero custom and Gitleaks findings.
- [x] Repeat audit at `c93ec74c24f034ee358d8655fcccbc2c3ede1045` (run 52036898360): 95 commits, 253 blobs, zero custom and Gitleaks findings.
- [x] Verified release audit at `88aff835bf0df049bf21f8ba3b5e75dc84dce53a` (run 52090314296): 183 reachable commits, 371 unique blobs, zero custom and Gitleaks git/dir findings.
- [x] Owner's publication decision: retain the challenge dataset needed by the app and evaluations; remove the two optional overview/scoring DOCX reference files from the current source tree. Original dataset IDs and attribution are retained.
- [ ] Confirm organizer-specific redistribution restrictions and owner acceptance of historical document metadata before publication. The DOCX files remain in older commits; removing them from the current source tree does not erase history. The public-repository requirement is not a claim of unrestricted reuse.
- [x] Repository creation time verified via authenticated GitHub REST metadata: `2026-12-26T13:26:26Z` (26 Dec 2026, 18:56:26 IST). Organizer's Round 2 notification, subject "Round 2 is live. Your brief is ready", received `2026-12-21T06:19:04Z` (21 Dec 2026, 11:49:04 IST), explicitly confirmed the brief was live. Repository creation is later than this notification; exact portal unlock instant is not separately available. No private email link or account details are published.
- [x] Latest application release and subsequent documentation commit `ec8946cd298016e12a4b0e0d7e1d20cf1a7e79a8` passed CI [52091117592](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52091117592): 184 reachable commits, 373 unique blobs, zero custom and Gitleaks git/dir findings. Recheck CI for this evidence-only revision before submission; pattern-based scans are not proof of absence of all sensitive data.
- [x] GitHub REST metadata on 27 Dec confirmed the owner had made the repository public (`private: false`). Organizer redistribution permission confirmation remains a separate open item.
- [ ] Recheck public repository, exact live link in incognito, MCP endpoint and submission fields at final release. Submit before official deadline.

The live evaluation deployment and GitHub repository are public; redistribution permission confirmation and final submission checks remain open. The above evidence is reproducible but does not substitute for the organizer's hidden tests or the owner's walkthrough.

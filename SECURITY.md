# Security and pre-publication audit

This repository is an evaluation simulator. Never use real delivery addresses,
payment data, personal customer data, or real merchant accounts in its tests.
Do not post access tokens, Groq keys or private security findings in public
issues. Report them privately to the repository owner.

## Full-history release gate

The Actions secret-audit job checks out full reachable history (not a shallow
checkout) without persisting its GitHub credentials. It runs:

1. A read-only Git snapshot audit of every reachable commit, unique blob, and
   historical path. This checks common credential formats, secret-file names,
   embedded SQLite files, and Office ZIP members without extracting files.
2. Gitleaks v8.30.1 on reachable Git patches and the current checkout, with
   fully redacted output and no network inside the scanner container. It reports
   rule names and commit references, not secret values; raw temporary reports
   and logs are discarded.

The local development working copy may have only the original two commits.
A local scan of that clone does not verify the remote history. The CI job
requires at least 80 reachable commits to catch a stale or incomplete checkout.
The audit does not scan unrelated repositories, deleted/unreachable refs,
external secret stores, provider account data, or encrypted/protected content.
It is pattern/entropy based, not proof of the absence of all secrets or PII.
Review brief/dataset redistribution permission and any sensitive metadata
before making the repo public.

If any finding is real, rotate/revoke the secret first, remove it from current
files, and coordinate any history rewrite with the owner; a deleted file alone
does not erase earlier commits. Do not weaken scanner rules to conceal a
finding. Review any suspected false positive and document narrowly justified
exceptions. Rerun the audit on the actual release commit before publication.

## Verified audit evidence

GitHub Actions [run 52028628051](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52028628051), commit c484a6f525af44aba2744894fc079ddb0f707574, 2026-12-27:

- 83 reachable commits and 222 unique blobs inspected.
- Custom historical audit: 0 findings.
- Gitleaks Git history: 0 findings.
- Gitleaks current checkout: 0 findings.

Latest verified pre-documentation [run 52048205475](https://github.com/NIKHIL1428/Twiggy-Genie/actions/runs/52048205475), commit `2ce8ef22788b13669b2b15ac5802bc778c38c157`, 2026-12-27: 152 reachable commits, 310 unique blobs, 0 custom historical findings and 0 Gitleaks Git and directory findings. Tests and container jobs also succeeded.

This records the actual completed secret-audit job, not a guarantee of all secrets or a claim about later revisions. Rerun on the final release commit before publication.

## Local verification

In an up-to-date full clone:

```powershell
python -m scripts.audit_history --require-commits 80
```

This will exit nonzero if history is incomplete or a finding needs review.
Never paste raw secret values or unredacted scanner output into chat.

## Deployment and abuse

Use HTTPS, a private provider key stored only in host secret settings, a
single replica with persistent storage, strict MCP host/origin allowlists,
and the persistent outbound provider attempt guard. The guard limits requests
but does not guarantee no token-quota exhaustion or no charges. See
DEPLOYMENT.md for deployment-specific checks. The public evaluation token
endpoint intentionally creates isolated test accounts. Application ingress
now enforces rolling per-process API/MCP limits: 600 requests/minute globally,
60 account creations/minute across signup and demo token issuance, 60 login
attempts/minute, 180 requests/minute per authenticated account, and 20 chat
requests/minute per account across streaming and non-streaming chat. A 64 KiB
request-body limit applies to write-method payloads, including chunked bodies.
The app returns 429 with Retry-After or 413 for oversized bodies. Limits use
authenticated user IDs rather than untrusted forwarded IP headers; token
rotation does not reset an account's allowance. Health and static UI assets
are exempt. See `.env.example` for configuration.

These limits are process-local and reset on restart; the separate provider
quota remains persistent. They cannot prevent upstream bandwidth exhaustion,
distributed denial of service, or deliberate shared-cap exhaustion. Managed
edge/WAF abuse controls remain a separate deployment responsibility. Run the
bounded hosted test `python -m scripts.ingress_smoke --base <deployment-origin>`
after deployment; it does not exhaust global quotas or invoke Groq.


## Hosted security verification (owner-run, 2026-12-27)

- 17/17 adversarial MCP checks passed: missing/revoked bearer, immutable saved diet/allergen/budget, peanut/non-veg/non-Jain dish rejection, closed restaurant and mismatched IDs, budget-preserving quantity changes, atomic unsafe swap rejection, fabricated/stale/replayed confirmations, cross-user cart/order isolation, extra challenge above INR 2,000, and exclusion of the injected R023 restaurant description from search/menu outputs. Expiration and concurrent checkout are covered by local unit tests. These results are not organizer hidden-test results and do not prove universal safety.
- 5/5 hosted redeploy persistence checks passed: same session, fresh login, cart revision, chat association and immutable order snapshot.
- 3/3 bounded live ingress checks passed: 413 on oversized payload; 429 with Retry-After on 21st deterministic chat; health and read-only cart remained available. Global cap stress, managed upstream edge/WAF and provider-quota exhaustion are not verified live.
- No LLM requests were made in these three suites. Full-history secret audit at the final release commit and redistribution/metadata permission review remain publication gates. Do not publish the repository before owner review.

## Reviewed design assets

The Figma-provided favicon and web-optimized logo and bowl photo are binary
presentation assets. On 2026-12-27 their byte-level credential-pattern scans
returned only the generic binary-review rule. PNG chunk review found only
IHDR, image data, physical-size/color chunks and IEND with no trailing bytes.
The optimized JPEG contained JFIF and image tables, with no EXIF or comment
header and a terminal EOI marker. The images were inspected in the deployed UI.
The custom audit permits only the three exact reviewed paths and SHA-256
values recorded in `scripts/audit_history.py`; changed bytes, unknown paths,
other binaries and credential matches remain reportable. Independent Gitleaks
scanning remains unchanged. Any new binary still requires review.

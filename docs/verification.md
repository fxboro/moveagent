# Verification

## Phase 4A - model gateway - 17 December 2026

- Baseline: clean synchronized worktree, no other active workspace session,
  **49 passed, 2 skipped**.
- Final isolated backend suite: **58 passed, 2 skipped**; one pre-existing
  Starlette/httpx deprecation warning. The two optional HTTP simulation tests
  were also run separately against the local Postman simulation: **2 passed**.
- Gateway integration uses a synthetic provider to exercise intake, Chief plan,
  research with receipts, QA, the director approval gate and approved drafting.
  Separate tests exercise legacy forced calls/drafting, demo zero-provider calls,
  malformed responses, unsupported requests, timeout, persisted receipts and
  budget retention, stale profiles, privacy/route blocks, explicit old-checkpoint
  binding,     compatibility selection, changed tool grants, reused call IDs, blocked provider
  redirects, missing credentials and migration rollback.
- Gateway design spec and generated OpenAPI syntax lint passed; OpenAPI matches
  `app.openapi()`. Local collection lint: one request, zero errors/warnings.
  Local synthetic demo health collection: **1 request, 1 assertion, 0 failures**.
  Postman was signed out; the local run succeeded without cloud publication.
- No paid provider calls, real candidate data or working-database changes were
  used. No UI changed, so frontend build/browser checks were not run for 4A.
  Paid live provider behavior and a multi-provider privacy policy remain unverified
  and unimplemented. See the [Phase 4A handoff](phase-4a-model-gateway.md) for
  contracts, configuration, migration, rollback and exact results.

## Phase 4 - Candidate Intelligence - 16 December 2026

- Phase 1-3 baseline: **41 passed, 2 skipped**, clean worktree and no active Phase 2
  writer found before editing.
- Full isolated backend suite: **49 passed, 2 skipped**. New coverage proves
  route-local offer questions do not block academic research, sourced pending
  proposals cannot overwrite verified facts, explicit director decisions preserve
  fact history, certificate revisions invalidate dependent research only,
  independent fresh work can be carried into reassessment with new scoped evidence,
  stale/certificate-dependent work is rerun, cross-case access is rejected,
  interrupted Chief handoff is retry-safe, and additive migration rolls back
  without removing prior records.
- Frontend typecheck and final production build passed: **110 kB** first-load JS.
- Design/OpenAPI syntax lint and exact generated-schema comparison passed.
  Postman collection lint: four saved requests, no errors/warnings. Final local
  synthetic run: **5 requests, 6 assertions, 0 failures**, including one bounded
  asynchronous brief-poll repeat.
- Production browser: 1440, 390 and 320 px plus 200% CSS-zoom stress check all
  produced zero document/intake horizontal overflow. Proposal controls measured
  at least 44 px high. Keyboard Tab/Enter rejected/accepted proposals, moved focus
  to status, persisted profile v2 and exposed historical-brief/dependency warnings.
  Stable case-opening/polling recorded zero console errors or HTTP responses >=400.
- Modern Web Guidance informed the UI. No paid calls, outbound messages,
  submissions, purchases, public deployment or cloud publication were performed;
  no live consultancy database was used.
- Native screen reader, actual browser zoom, automated Lighthouse/axe and paid live
  reasoning remain unverified. See the [Phase 4 handoff](phase-4-candidate-intelligence.md)
  for contracts, changed files, migration/rollback, reproduction, detailed evidence
  and limitations.

## Phase 3 — department coordination — 16 December 2026

- Phase 1/2 baseline: 32 tests passed before edits; clean synchronized worktree and
  no active Phase 2 writer found.
- Full isolated backend suite: **41 passed, 2 skipped**. Coordination tests cover
  duplicate dispatch, concurrent claims, lease takeover, persisted receipt recovery,
  model approval denial, scoped evidence/tools, stale assessments, fact changes during
  work, bounded retries/budgets, pause/restart and reversible migration.
- Frontend typecheck and production build passed (108 kB first-load JS).
- OpenAPI/design spec lint passed; Postman collection lint passed (8 requests,
  0 errors/warnings). Final local synthetic collection: **9 executed requests,
  15 assertions, 0 failures** (8 saved requests, one bounded asynchronous QA poll).
- Browser checks at 1440 px, 390 px and 320 px: zero horizontal overflow; keyboard
  pause/resume, department selection, handoff disclosure and case opening worked.
  Department controls measured at least 44 px high; sampled muted contrast 6.31:1;
  200% CSS zoom produced no overflow. Core flows also passed against the production
  bundle, with 0 observed console errors/failing HTTP responses during the measured
  flow. One local department-open smoke measured 826 ms including automation waits.
- No paid calls, submissions, messages, purchases, deployment or cloud publication.
  Original consultancy data was not used. Modern Web Guidance informed the UI.
- See [Phase 3 handoff](phase-3-coordination.md) for changed files, migration/rollback,
  contracts, exact reproduction, operational roles and unverified limitations.

## Phase 2 — candidate memory and safe reassessment — 15 December 2026

- Isolated pytest database: **32 passed, 2 skipped**. New coverage in `backend/tests/test_candidate_memory.py` verifies:
  - Recording a previously missing verified German B2 language certificate, running versioned reassessment v2, exact-quote validation against versioned facts (not in `raw_cv_text`) while preserving `raw_cv_text` intact, and before/after comparison with human recheck items.
  - Prior v1 evidence, approvals, and dossiers preserved read-only; prior approval cannot unlock v2; stale browser tabs submitting old `assessment_id` or `profile_version` receive `409 Conflict`.
  - Verification boundary enforcement: self-reported origins cannot be marked `verified_document` (`422`), verified documents require an exact `source_quote` (`422`), unknown values are allowed, and fact corrections supersede prior versions without mutating history.
  - Cross-candidate isolation: Candidate 2 cannot retrieve Candidate 1's facts, correct facts (`404`), answer questions (`404`), view Candidate 1's assessments (`404`), or compare them (`404`).
  - Stale worker and changed-profile resume protection: old workers cannot release drafts after profile/assessment changes; resuming a failed run succeeds only when unchanged and returns `409` after a material fact update.
  - Pre-upgrade SQLite database migration preserves all original legacy and research records, removes `UNIQUE(candidate_id)` on `research_runs`, backfills `active_run_id`/`run_id`, and rolls back cleanly via `downgrade_candidate_memory`.
- Frontend: `npm run typecheck` and `npm run build` passed (106 kB first-load JS). Modern Web Guidance informed native form semantics, verification-boundary feedback, `:user-invalid`/`aria-invalid` cues, and responsive layout.
- API contract & Postman: `postman spec lint docs/openapi.json --issueType=syntax` passed (0 issues); `postman collection lint postman/collections/research` scanned 7 requests with 0 errors/warnings; `postman collection run postman/collections/research` against an isolated local SQLite DB passed **7 requests, 16 assertions, 0 failures**. No cloud workspace publication or paid live calls were made.
- Browser verification (1440 px desktop, 390 px narrow mobile, keyboard Tab/Enter) against an isolated synthetic DB verified inline inbox question answering, outdated recommendation banner, adding/superseding structured facts, versioned reassessment (v1 -> v2 -> v3), before/after comparison, read-only historical assessment inspection, keyboard tab switching across all three case record sections, and 0 horizontal overflow on desktop and mobile.
- Unverified: paid live GPT-4o reassessment runs, automated Lighthouse contrast audit, and native screen-reader pass.

## Phase 1 — case inbox — 15 December 2026

- Isolated pytest database: **27 passed, 2 skipped**. New coverage proves queue-count
  reconciliation, missing/expired/demo/technical issue classification, lightweight
  payloads, stale evidence becoming non-approvable, unknown ownership, and reversible
  migration with original rows preserved.
- `npm run typecheck` passed. `npm run build` passed; the static page first-load
  JavaScript is 101 kB.
- OpenAPI syntax lint: no issues. Postman collection lint: five requests, no errors
  or warnings. The saved inbox request passed **4/4 assertions** against an isolated
  local database; it verified HTTP 200, reconciled counts, sensitive-body absence and
  actionable targets. No workspace publication or cloud call was made.
- Browser verification used a separate temporary SQLite database with seven synthetic
  cases: queued/active, failed, demo, research approval, expired evidence, completed
  drafts and a separate legacy approval. At 1440 px and 390/375 px layouts, filters
  retained state, counts reconciled, the long name wrapped, body overflow was zero,
  and each row opened the expected research, retry, refresh, legacy or draft action.
  Keyboard Tab reached the queue filter and Enter opened the selected case.
- A 3.5-second poll preserved the research option, acknowledgement and review note.
  The expired case disabled approval and retained the explicit fresh-research action.
  Stale detail eligibility is recomputed server-side before it reaches the review UI.
- Modern Web Guidance informed semantic table/mobile-card structure, container-based
  reflow, focusable scrolling, wrapping, and scalable spacing. Automated Lighthouse
  contrast scoring and a real screen-reader pass remain unverified.

## Route-aware research implementation — 7 December 2026

## Route-aware research implementation

- Backend: **27 passed**, including legacy workflow/export regression tests, mixed degree/Ausbildung/card handoffs, human approval enforcement, unavailable/contradictory claims, stale-source rejection, exact quotes and cross-run evidence isolation, DNS pinning/redirect policy, HTML/PDF extraction, schema failures, tool permissions, durable receipts and budgets.
- Two of those checks use the real OpenAI SDK against the saved **local Postman HTTP simulation**: multi-step tool calling and HTTP 500 recovery. Its request log confirmed five requests (four 200, one 500). No paid OpenAI calls were made.
- Frontend: `npm run typecheck` and `npm run build` passed; production page generated at 98.3 kB first-load JS. Modern Web Guidance informed native form controls, visible labels, status text, source disclosures and responsive review layout.
- API contract: `postman spec lint docs/openapi.json --issueType=syntax` passed, no issues. `postman collection lint postman/collections/research` scanned four requests with no errors or warnings.
- API collection against isolated demo QA database: **4 requests, 7 assertions, 0 failures**. Initial sandbox attempts were blocked with localhost EACCES; rerunning outside the sandbox passed. No cloud workspace was used.
- Live read-only HTTP smoke: `https://www.make-it-in-germany.com/en/` retrieved successfully through the restricted downloader (118,383 bytes, HTML). This verifies transport, not immigration requirements.
- Playwright and bundled Chromium installed. JavaScript source rendering remains unverified at runtime.
- Browser UI check could not run: Chrome connection unavailable, and the in-app browser webview timed out attaching twice. Desktop/mobile visual layout, focus/keyboard behavior and accessibility audit remain unverified for the new review panel.
- `.env.example` now contains placeholders. A credential-like value previously present there should be rotated if active; rewriting the file does not remove Git history.

Reproduce the HTTP simulation checks:

```powershell
postman simulation run postman/simulations/research/research.sim.yaml --port 4012 --no-history --output ndjson
# Separate terminal:
$env:MOVEAGENT_SIMULATION_URL='http://127.0.0.1:4012/openai/v1'
.venv/Scripts/python.exe -m pytest backend/tests -q
```

Without the simulation variable, the two HTTP checks skip; 25 local tests remain. Use a separate demo database and port 8011 to run `postman collection run postman/collections/research` (creates synthetic records). The local CLI is signed out; governance lint requires login, syntax lint and local collection runs do not. `postman status` is unavailable in CLI 1.73.0. Skill-update checking could not resolve the remote host, so installed guidance was retained.

Not verified: paid GPT-4o reasoning, Brave credentials/search responses, official-source completeness, actual candidate eligibility or public deployment. Demo stops at needs_review and never fabricates verified evidence.

## Previous baseline — 8 November 2026

- `npm run build`: passed with Next.js 14.2.35, including TypeScript validation and production page generation.
- `python -m pytest backend/tests -q`: 5 passed. The installed Starlette reports a test-client deprecation warning for httpx; no test failures.
- Browser: opened the running Next.js dashboard, submitted a synthetic demo candidate, observed four scores and ten distinct matches, selected all ten, released drafting, and observed completed status with three drafts and enabled PDF/Word controls.
- Desktop (1440 px) and narrow default browser layouts inspected. Screenshot saved in `artifacts/commander-dashboard.jpg`.
- PDF signature and DOCX archive/content validated by automated tests.
- OpenAPI schema exported to `docs/openapi.json`.
- Missing live credentials tested: live mode fails visibly without producing mock scores.

Not verified: paid/live GPT-4o calls, institution-specific recognition, current migration eligibility, regulatory news, PDF OCR, public deployment, full visual pagination of long exports, and Unicode font coverage in PDF.

Postman CLI 1.73.0 is installed but signed out and does not expose the skill-documented `status` command. Connected Postman discovery was therefore skipped; local FastAPI tests and the exported OpenAPI contract provide the API evidence.

The local database contains one synthetic browser-test profile named `Demo Candidate`. No real candidate information was used.

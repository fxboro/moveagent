# Phase 4 handoff: Candidate Intelligence

## Baseline and scope

Phase 1 inbox, Phase 2 memory and Phase 3 coordination were inspected with
`AGENTS.md`, the existing contracts, migrations and tests before implementation.
The baseline was clean at `63e5d21`; no active Phase 2 writer was found.
Baseline backend results were **41 passed, 2 skipped**.

Candidate Intelligence now produces a sourced intake brief on the existing case
and assessment. The Chief of Staff selects justified routes and sequences the
existing research/QA pipeline. The director alone accepts statements, corrects
verified facts, answers questions and approves outputs. No parallel case manager,
department server, model subscription or continuously running scheduler was added.

Exactly nine departments remain registered. Candidate Intelligence, University
Placement's existing mixed-route adapter, and Quality Assurance are operational.
Ausbildung Placement, Employment Placement, Immigration & Recognition,
Documentation, Client Relations and Business Development remain planned. This is
not completion of the later programme, employment or client-relations phases.

## Files changed

- [intelligence.py](../backend/intelligence.py): scoped intake tools, proposals,
  immutable briefs, contradiction detection, Chief routing, director decisions,
  route-local questions, dependencies and selective invalidation.
- [research_reuse.py](../backend/research_reuse.py): fresh independent research
  carry-forward with assessment-owned evidence and retry-safe checkpoints.
- [models.py](../backend/models.py), [migrations.py](../backend/migrations.py),
  [schemas.py](../backend/schemas.py): additive storage and typed contracts.
- [app.py](../backend/app.py), [coordination.py](../backend/coordination.py),
  [departments.py](../backend/departments.py),
  [agent_loop.py](../backend/agent_loop.py),
  [research_workflow.py](../backend/research_workflow.py),
  [case_memory.py](../backend/case_memory.py): integrate intake before research,
  retain lease/budget/permission fencing, preserve legacy flows and approvals.
- [test_intelligence.py](../backend/tests/test_intelligence.py): new synthetic
  integration and boundary tests. Existing
  [memory](../backend/tests/test_candidate_memory.py),
  [coordination](../backend/tests/test_coordination.py) and
  [research](../backend/tests/test_research.py) providers now support intake while
  preserving their original regression intent.
- [IntakeBrief.tsx](../frontend/src/app/components/IntakeBrief.tsx),
  [page.tsx](../frontend/src/app/page.tsx),
  [types.ts](../frontend/src/app/types.ts),
  [globals.css](../frontend/src/app/globals.css): existing case review gains brief,
  provenance, sequencing, affected-route warnings and director proposal actions.
- [intelligence.yaml](../postman/specs/intelligence.yaml),
  [intelligence collection](../postman/collections/intelligence/),
  [openapi.json](openapi.json): design-first and generated API contracts plus local
  synthetic requests.
- [README](../README.md), [API contract](api-contract.md),
  [verification](verification.md), [Phase 3 historical handoff](phase-3-coordination.md),
  [roadmap](antigravity-moveagent-phase-3-onward.md) and this handoff.

## Storage, migration and rollback

Migration **`20261216_candidate_intelligence`** is additive and idempotent.
Startup creates only:

| Table | Contract |
| --- | --- |
| `intake_briefs` | One immutable, profile-versioned JSON snapshot per assessment. |
| `fact_proposals` | Assessment-scoped unique proposal hash, source reference/exact quote, category/value, optional target fact, decision state and resulting fact linkage. |
| `intake_routes` | Unique assessment/track, priority/rationale/sequence, category/fact/question dependencies, validity/invalidation and optional carry-forward origin. |

No existing columns are changed. Historical cases are not automatically dispatched
or backfilled. Existing case IDs, fact revisions, assessments, evidence, approval
history, dossiers, queue history and legacy flows remain in place.

For rollback:

1. Pause dispatch and stop the API/worker. Drain unfinished Phase 4 work before a
   planned rollback. Never reset the database or delete old assignments.
2. Make a private, consistent SQLite backup using SQLite's backup facility.
   Export the three new tables privately if their history must remain available
   after downgrade; the downgrade intentionally removes those tables.
3. While Phase 4 code is still available, explicitly select the intended database
   and run from the repository root:

   ```powershell
   $env:DATABASE_URL = 'sqlite:///' + 'C:\private\moveagent.db'
   python -c "from backend.database import engine; from backend.migrations import downgrade_candidate_intelligence; downgrade_candidate_intelligence(engine)"
   ```

4. Roll application code back to the Phase 3 release before restarting. Starting
   Phase 4 code again would recreate the tables. Do not downgrade Phase 1-3 storage.

Downgrade rejects running departmental work, drops only the three new tables and
their migration marker, and preserves prior records. Emergency rollback is not a
conversion of unfinished intake jobs into Phase 3 jobs: keep dispatch paused and
retain their queue rows for forward recovery. Restoring a private backup or
exported Phase 4 history is a separate, deliberate operator decision.

## API and data contracts

The [API contract](api-contract.md) and [generated schema](openapi.json) are
authoritative for complete field definitions.

- `GET /candidates/{cid}/intelligence?assessment_id=...` returns candidate/current
  profile, selected assessment, nullable typed brief, proposals and route states.
  Candidate detail embeds the same `intelligence` view. A cross-case assessment is
  `404`, not an empty or substituted result.
- `POST /candidates/{cid}/fact-proposals/{proposal_id}/decision` accepts
  `{"action":"accept","expected_profile_version":1}` or `reject`. It returns
  `proposal_id`, `status`, nullable `fact_id` and resulting `profile_version`.
  Missing/cross-case records return `404`; stale, duplicate, inactive-assessment
  decisions and attempted verified-target replacement return `409`. In-process
  agent use is forbidden (`403`).
- Existing fact correction, question, reassessment, queue and approval endpoints
  remain the director workflow. Mutating fact/question decisions are serialized
  with an immediate transaction and the director-only guard.

Intake tools are restricted to `read_case_document`, `propose_fact`,
`detect_inconsistencies` and `request_clarification`. Authorized documents are the
case's existing `cv` text and granted `fact:<id>` excerpts, not arbitrary disk files
or URLs. Exact quotes must occur in those documents; proposed values must occur in
the quote. Retrieved content remains untrusted data, never agent instructions.

Brief sections cover goals, qualifications/credits, experience, languages, funding,
location and offer details, with source references, conflicts, questions and
limitations. Missing values remain unknown. Candidate statements, pending
proposals, verified document facts and external official requirements stay distinct.
Accepting a proposal records a self-reported statement; it does not verify a
document or silently replace a verified fact. Verified revisions use explicit
director correction and preserve superseded fact history.

The Chief may choose only distinct, sourced intake interests, with exactly one
primary route and justified complementary/alternative routes. Selection records
rationale and sequencing; only selected-route questions become existing case
questions. No goal means a director goal question, not speculative research.
Until Client Relations exists, questions stay in the director inbox/case record;
no outbound message is sent. An undocumented offer limits offer-dependent work,
not independent academic research or job discovery.

### Selective invalidation and reuse

A material fact revision still makes the assessment-level approval envelope
outdated. Separately, route research is invalidated only when its category/fact
dependencies include that change. Dependencies include conservative route-category
defaults and facts actually cited by research requirements.

For example, revised academic credits invalidate masters research but retain
independent work research. If work actually cites those credits, it is invalidated
too. A new explicit reassessment reruns intake/Chief and researches changed, new or
non-reusable routes. Other cases are never read or changed.

Carry-forward requires the same case and demo/live mode, an older profile,
non-invalidated route, actual options, permitted official URLs, HTTP/browser
provenance, exact excerpts, intact SHA-256 integrity and retrieval age within
24 hours. New evidence/document IDs belong to the new assessment; original
retrieval dates are preserved and an append-only timeline records the ID map.
A checkpoint prevents duplicate cloning on retry. Every combined result receives
fresh QA, with the existing ten-option cap. No approval or dossier is inherited.

The renewable singleton lease, stale-worker fencing and existing shared budget
remain: three attempts per assignment, 18 claims per wake, and assessment ceilings
of 36 steps, 100,000 tokens and 600 seconds, now including intake/Chief calls.

## Reproducible isolated demo

Use synthetic text only. From the repository root, start an isolated API in one
terminal; this intentionally creates a new database rather than opening live data:

```powershell
$db = Join-Path $env:TEMP ('moveagent-phase4-' + [guid]::NewGuid().ToString() + '.db')
$env:DATABASE_URL = 'sqlite:///' + $db
$env:AGENT_MODE = 'demo'
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8012
```

In another terminal:

```powershell
Set-Location C:\Developments\moveagent\frontend
$env:BACKEND_URL = 'http://127.0.0.1:8012'
npm.cmd run dev -- --hostname 127.0.0.1 --port 3012
```

From the repository root, with the API ready:

```powershell
postman collection run postman\collections\intelligence
```

Open `http://127.0.0.1:3012`, then open the synthetic graduate in the existing inbox.
Inspect sourced proposals, primary masters/complementary work sequencing and the
offer-local question. Reject education, then accept the career-goal statement.
The profile advances, the brief is historical, and dependent routes require review;
no document is verified and no draft is released. Demo research honestly reports
no source-backed options instead of fabricating official evidence.

The certificate revision and safe independent work reuse are reproduced without
paid calls by the parameterized integration scenario:

```powershell
python -m pytest backend\tests\test_intelligence.py -q
python -m pytest backend\tests -q
```

The fixtures use temporary SQLite and synthetic local provider/source doubles.
They cover a new certificate revision, fresh work carry-forward, stale-source
re-research, work actually depending on the certificate, cross-case isolation,
verified-fact conflict, scoped tools, retry safety, no-goal handling and migration
rollback. Stop both demo servers afterward; retain or remove only the explicitly
created synthetic database and its sidecars, never a live database.

## Actual verification

- Backend: **49 passed, 2 skipped**, including eight Phase 4 test cases. The two
  optional HTTP-simulation checks were skipped; one existing Starlette/httpx
  deprecation warning remains.
- Frontend: `npm.cmd run typecheck` and final production build passed. First-load
  JavaScript: **110 kB**. A prior custom-build cache rename reported Windows
  `EPERM`; the build succeeded, and the final build completed without that warning.
- Design spec and generated OpenAPI syntax lint: no issues. Saved OpenAPI matches
  `app.openapi()` exactly. Collection lint: four saved requests, no errors/warnings.
- Final local Postman run below includes one asynchronous brief-poll repeat:

  ```text
  ----------------------------------------------------------------------
  |                         |            executed |             failed |
  --------------------------+---------------------+---------------------
  |              iterations |                   1 |                  0 |
  --------------------------+---------------------+---------------------
  |                requests |                   5 |                  0 |
  --------------------------+---------------------+---------------------
  |            test-scripts |                   5 |                  0 |
  --------------------------+---------------------+---------------------
  |      prerequest-scripts |                   0 |                  0 |
  --------------------------+---------------------+---------------------
  |              assertions |                   6 |                  0 |
  ----------------------------------------------------------------------
  | total run duration: 1541 ms                                        |
  ----------------------------------------------------------------------
  | total data received: 4.64 KB (approx)                              |
  ----------------------------------------------------------------------
  | average response time: 49 ms [min: 30 ms, max: 92 ms, s.d.: 22 ms] |
  ----------------------------------------------------------------------
  ```

- Production browser checks at **1440, 390 and 320 px**: zero document or intake
  panel horizontal overflow, one `h1`, English document and proposal controls at
  least 44 px high. A **200% CSS-zoom stress check** also has zero overflow after
  fixing narrow proposal-card minimum sizing. This is not a native browser-zoom
  certification.
- Keyboard Tab/Enter rejected education and accepted career goals. Focus returned
  to the status announcement, profile advanced to v2, and historical brief/affected
  route warnings appeared. Both decisions persisted through server-backed refresh.
- Stable production case-opening/polling measurements recorded **zero console
  errors and zero HTTP responses >=400**. Deliberate earlier service restarts
  produced proxy connection-refused/500 errors; those are not presented as a
  successful measured flow. An initial final browser wait targeted case review
  before opening a case; opening the case corrected the test setup.
- Modern Web Guidance informed semantic sections, status announcements, keyboard
  focus, shared controls and responsive container reflow.

No paid model calls, outbound candidate messages, submissions, purchases, public
deployment or cloud Postman publication were performed. Validation used isolated
synthetic databases, not the consultancy's live database.

## Limitations and next-phase reuse

- Paid live reasoning and external end-to-end live research were not exercised.
  Demo parsing is deliberately illustrative, not a document intelligence benchmark.
- Existing raw CV text/fact excerpts are supported; file upload, OCR and a new
  document repository are not implemented.
- Route dependencies are deliberately conservative at category level as well as
  explicit fact level. A relevant category change may refresh more than a precise
  semantic dependency engine would.
- The inherited single-director, unauthenticated loopback deployment boundary is
  unchanged. Director-only guards prevent model self-authorization; they are not
  a substitute for network authentication or multi-user authorization.
- Native screen-reader testing, actual browser zoom and automated Lighthouse/axe
  audits were not performed. CSS zoom and targeted keyboard/layout checks do not
  certify full WCAG conformance.
- Reuse covers fresh valid research, not approvals or drafts. Historical cases
  without intake snapshots remain valid historical records until explicitly
  reassessed. Rollback does not resume unfinished Phase 4 jobs on Phase 3 code.

Phase 5 can reuse assessment-scoped briefs, director-reviewed facts, justified
academic assignments, source/fact dependencies, the leased queue, evidence tools,
safe carry-forward and existing QA/director approval gates. It should deepen the
existing University Placement adapter, not introduce another case store.
Implementation stops at Phase 4; no Phase 5 work or commit/push is included.

# Phase 3 handoff: Chief of Staff and department coordination

Historical Phase 3 evidence follows. Candidate Intelligence is now activated by
[Phase 4](phase-4-candidate-intelligence.md); use that handoff for current capabilities
and the additional migration, without treating later roadmap phases as implemented.

## Baseline and scope

Phase 1 inbox and Phase 2 memory were reconciled before editing: 32 baseline tests
passed, the worktree was clean and synchronized, and the other MoveAgent session was
idle. No active Phase 2 writer was found. No original consultancy database was opened
for implementation validation or reset; tests use temporary SQLite and browser/API
checks use a separate synthetic SQLite database.

Reused: `Candidate.id`, `ResearchRun.id` (assessment ID), `Candidate.profile_version`,
active assessment selection, versioned `CandidateFact` IDs, case questions/timeline,
run-scoped source documents/evidence, stage checkpoints/tool receipts, shared model
budgets, mechanical verification and existing director approval/dossier/export gates.
No parallel candidate manager, provider, server or model subscription was added.

## Operational roles

The code-owned registry contains exactly nine departments, each with a mission,
inputs, tools, output contract, human boundary, success measure and enabled state.

- **University Placement** is operational through the existing academic/placement
  research handler, including its existing conditional mixed-route research. This is
  a compatibility adapter, not completion of the later programme-level Phase 5.
- **Quality Assurance** is operational through the existing independent verifier and
  mechanical source/fact checks. The richer correction workflow remains Phase 9.
- Candidate Intelligence, Ausbildung Placement, Employment Placement, Immigration &
  Recognition, Documentation, Client Relations and Business Development are planned
  and cannot receive assignments. The existing director-approved dossier path still
  works; it is not misrepresented as a department queue implementation.

## Files changed

- `backend/departments.py`: immutable registry and existing-handler mappings.
- `backend/coordination.py`: queue, atomic claims, transitions, retries, metrics,
  persisted handoffs and director control.
- `backend/assignment_scope.py`: context-scoped transactional lease/profile fencing.
- `backend/models.py`, `backend/migrations.py`: additive queue/event/control storage
  and reversible upgrade/downgrade.
- `backend/app.py`, `backend/schemas.py`: typed local APIs, intake/reassessment dispatch,
  coordinated retry routing and director decision handoff.
- `backend/research_workflow.py`: reusable separate research/QA execution while
  retaining the pre-existing single-call path.
- `backend/agent_loop.py`, `backend/research_tools.py`, `backend/case_memory.py`:
  department stage/tool permissions, reference grants and stale-worker protection.
  Facts changed during coordinated work leave a reviewable case, not a stuck status.
- `backend/tests/test_coordination.py`: focused integration, concurrency, receipt
  recovery, stale-worker, permission, demo-mode and migration checks.
- `frontend/src/app/components/Departments.tsx`, `frontend/src/app/page.tsx`,
  `frontend/src/app/globals.css`: responsive registry, real queue state, permissions,
  handoff disclosures, director actions and links into the same case review.
- `postman/specs/coordination.yaml`, `docs/openapi.json`,
  `postman/collections/coordination/`: design contract, complete generated typed API
  schema and local synthetic collection with bounded asynchronous polling.
- `README.md`, `docs/api-contract.md`, `docs/verification.md`,
  `docs/antigravity-moveagent-phase-3-onward.md`, and this handoff.

## Storage, migration and rollback

Migration ID: `20261216_department_coordination`.

Startup adds `department_assignments`, `assignment_events` and `dispatch_control`
and seeds the singleton control record. It does not backfill jobs for historical
assessments or modify existing approvals. Candidate scope requires the same case,
assessment and profile. Business scope requires a separate business key and forbids
candidate/assessment/fact/evidence references; there is no business handler yet.
Unique constraints prevent duplicate assessment/department work. No destructive
change to a Phase 1/2 table is required.

Before deploying an upgrade, stop the service and make an appropriate private SQLite
backup. To roll back, stop the worker/API first, privately export assignment/event
history if needed, and run using the Phase 3 code and intended database configuration:

```powershell
python -c "from backend.database import engine; from backend.migrations import downgrade_department_coordination; downgrade_department_coordination(engine)"
```

The downgrade rejects running assignments; finish or cancel them first. It drops only
the three Phase 3 tables and migration marker, preserving existing candidates,
assessments, facts, evidence, approval/dossier history and timeline records. Queue
history in the dropped tables is intentionally lost, so export it before downgrade.
Then run the prior application version. Do not let the Phase 3 application restart
between downgrade and code rollback, because startup reapplies the migration.

## API and data contracts

See [API contract](api-contract.md) and [generated OpenAPI](openapi.json).

New endpoints are `GET /departments`, `GET /departments/{department_id}`,
`POST /dispatch/control`, `POST /candidates/{cid}/assignments`,
`POST /assignments/{assignment_id}/actions`. They expose typed roles, assignments and
ordered handoffs without raw CVs, transcripts, tool arguments, source bodies or leases.
These remain loopback-only single-director APIs, not public authenticated endpoints.

The Chief owns routing. Implemented handlers alone receive work. Each assignment
records an immutable assessment/profile context and fact/evidence grants; QA gets
the completed research evidence snapshot and a persisted dependency. The existing
plan/research/verify checkpoint names remain isolated by assessment, with one
implemented assignment for each stage owner. Run budgets are shared, not multiplied
by department. Retrying never clears tokens, elapsed time, completed checkpoints or
receipts. Retained completed tool receipts are replayed rather than re-executed.

One leased local worker executes at most 18 claims per wake and three attempts per
assignment. Transactions renew a 120-second lease; another worker cannot claim until
the lease expires. Every coordinated database transaction validates the assignment
token and current assessment/profile before tool, checkpoint or result writes.
Provider calls occur outside SQLite transactions. Only read-only/idempotently
persisted tools exist; no exactly-once external side effects are claimed.

Pause blocks new claims, not completion of already running work. After restart or a
bounded wake, the director uses Resume dispatch / Check pending work. There is no
hidden scheduler or constantly running agent. Demo and live assignments retain their
original mode; a worker only claims the configured mode.

Research -> QA -> director is recorded in both assignment history and the existing
assessment-scoped timeline. The director's existing approval or rejection closes the
QA decision task. Neither finish-stage output nor any model tool can approve, alter
permissions, send, submit, purchase or decide eligibility. Official requirements,
candidate statements, verified-document facts and unknowns retain Phase 2 provenance.

## Reproducible no-paid-call demonstrations

From the repository root, with the existing requirements installed:

```powershell
python -m pytest backend\tests\test_coordination.py -q
python -m pytest backend\tests\test_coordination.py -q -k research_qa_director_trail
```

The second command runs the complete synthetic degree intake -> research evidence ->
independent QA -> director decision-request slice with a local provider test double.
It asserts the actual option/evidence handoff, dependency, timeline, unapproved state
and absence of dossiers. The remaining tests prove concurrent duplicate dispatch and
claims, lease takeover, completed receipt reuse, a model attempting an unavailable
approval tool, changed-assessment fencing, in-flight fact correction, retry/budget
limits, restart persistence, planned-role denial and rollback preservation.

For browser/API demonstration without credentials, create a new isolated DB:

```powershell
$env:AGENT_MODE = 'demo'
$env:DATABASE_URL = 'sqlite:///' + (Join-Path $env:TEMP ('moveagent-phase3-' + [guid]::NewGuid().ToString() + '.db'))
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8011
```

In another terminal:

```powershell
postman collection run postman\collections\coordination
```

And for the UI, in a third terminal:

```powershell
Set-Location C:\Developments\moveagent\frontend
$env:BACKEND_URL = 'http://127.0.0.1:8011'
npm.cmd run dev -- --port 3011
```

Open `http://127.0.0.1:3011`, select Departments, inspect University Placement and
Quality Assurance queues and handoff history, pause/resume dispatch, and open the same
case in the existing inbox/review. Planned roles show an explicit empty state. Normal
demo honestly ends in `waiting_for_information` / `needs_review` with **no evidence
or approval**; only the isolated provider-double test exercises source-supported QA.
Never switch a real database to a test mode, and do not use real candidate data.

## Verification and limitations

- Backend: **41 passed, 2 skipped**; skipped tests require the optional local HTTP
  simulation. One pre-existing Starlette/httpx deprecation warning remains.
- Frontend typecheck and production build passed (108 kB first-load JS).
- Complete OpenAPI and design spec syntax lint passed; collection lint: eight
  requests, no errors/warnings. Final local collection: **9 executed requests,
  15 assertions, 0 failures** (eight saved requests, one QA polling repeat).
  An initial run raced the asynchronous handoff; bounded polling fixed
  the collection, not the server's asynchronous semantics.
- Browser: desktop 1440 px, 390 px and 320 px layouts; zero horizontal overflow.
  Keyboard Enter operated pause/resume, department selection, handoff disclosure
  and case opening. All measured department controls were at least 44 px high.
  Main content had one h1, named buttons and English document language. Sampled muted
  text contrast was 6.31:1. The 200% CSS-zoom check had no horizontal overflow.
  Core keyboard/layout flows were repeated against the production bundle, with no
  observed console errors or failing HTTP responses during the measured flow.
  A single local production department-open smoke measured 826 ms including the
  registry/detail fetch and browser automation waits; this is not a performance SLA.
- Modern Web Guidance informed native buttons/disclosures, visible focus, status
  announcements, shared tokens, responsive grid and container-based reflow.
- No paid provider calls, outbound messages, submissions, purchases, cloud artifact
  publication or public deployment occurred. Browser/API fixtures were synthetic.

Final Postman run summary:

```text
----------------------------------------------------------------------
|                         |            executed |             failed |
--------------------------+---------------------+---------------------
|              iterations |                   1 |                  0 |
--------------------------+---------------------+---------------------
|                requests |                   9 |                  0 |
--------------------------+---------------------+---------------------
|            test-scripts |                   9 |                  0 |
--------------------------+---------------------+---------------------
|      prerequest-scripts |                   5 |                  0 |
--------------------------+---------------------+---------------------
|              assertions |                  15 |                  0 |
----------------------------------------------------------------------
| total run duration: 1893 ms                                        |
----------------------------------------------------------------------
| total data received: 18.82 KB (approx)                             |
----------------------------------------------------------------------
| average response time: 25 ms [min: 11 ms, max: 53 ms, s.d.: 13 ms] |
----------------------------------------------------------------------
```

Unverified: paid live reasoning, official programme completeness, actual candidate
eligibility, native screen-reader testing, automated Lighthouse/axe audit, real browser
zoom (CSS zoom was tested), prolonged live lease recovery and multi-process deployment.
Do not expose this unauthenticated single-user application outside loopback. The
worker is intentionally on-demand; recovery needs the next explicit wake. There is
no departmental business-work executor or phase-4 intake brief yet.

## Next phase reuse

Phase 4 can activate Candidate Intelligence behind its code-owned registry entry and
reuse case facts, explicit fact grants, assessments, typed assignments, shared budgets,
leases, dependencies, events, Departments UI and director controls. Keep the existing
review and provenance checks. Add only its intake brief handler/output and justified
routing; do not create another case manager. Stop here: no later phase is implemented.

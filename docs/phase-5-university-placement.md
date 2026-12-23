# Phase 5 handoff: University Placement

## Scope and workflow

University Placement remains one of the existing nine departments. Its
bachelor's and master's research uses the shared Python model gateway and the
Chief of Staff's current assignment queue. Existing approval gates and the
separate ten-choice legacy workflow are unchanged.

The internal operation is `university_programme_research`, owned by
`university_placement`. It uses a separate `university_programmes` checkpoint
and route pin from general placement research. Its contract is declared in
`backend/model_gateway.py` and mirrored in
`postman/specs/model-gateway.yaml`:

- Minimum inputs: `profile.authorized_facts`,
  `orchestrator_plan.recommendations`, `remaining_option_limit` and
  `official_domains`.
- Required route capabilities: `tool_calls`, `structured_output` and
  `external_tools`.
- Permitted tools: the existing allowlisted search, HTTPS retrieval, isolated
  read-only browser, PDF extraction, evidence, requirement-comparison and
  human-review tools.
- Output: `UniversityProgrammeResearchProposal`, with institution, degree,
  intake, application channel, subject and credit requirements, language,
  fees, deadlines, exact candidate evidence, gaps, next action, and a required
  explanation for each unavailable academic track.
- Shared assignment limits: 36 steps, 100,000 token budget, 600 seconds and at
  most ten total options across carried academic and other department routes.
- Failure: fail visibly and retain the pinned route, checkpoint, receipts and
  budget. Chief may retry/resume within existing limits. The gateway does not
  silently switch providers or relax permissions.

Resolution applies data permissions, required capabilities, remaining hard
budget and configured preference before a provider call. The operation's
compatibility policy retains the configured, tested OpenAI chat-completions
route (`OPENAI_MODEL`, default `gpt-4o`); it does not infer protocol or schema
compatibility from an OpenAI-style URL. A cloud-denied, unavailable,
incapable, over-budget or otherwise unconfigured route does not fall back to
the compatibility adapter.

Every known programme field is linked to persisted evidence. The API response
includes the saved source excerpt, source URL, title, retrieval timestamp and
retrieval method; it does not trust a model-supplied source date. An exact
deadline backed only by a generic homepage is made unknown and added to gaps.
Candidate evidence must be an exact CV or authorized versioned-fact quote.
Credit equivalence remains explicitly unknown pending an institutional or
recognition decision. Programme claims are flattened into the proposal so the
existing independent Quality Assurance assignment reviews them before the
director can approve options.

Unresolved recognition or equivalence questions are added to the director's
case questions with an explicit notice that Immigration & Recognition is
currently planned and unavailable. No handler or assignment is enabled for
that planned department.

## Configuration and cost boundaries

The existing backend configuration applies:

```text
MOVEAGENT_DATA_POLICY=cloud_authorized
MODEL_GATEWAY_CLOUD_ACCESS=allowed
OPENAI_MODEL=<configured model identifier>
OPENAI_API_KEY=<server-side only>
RESEARCH_ALLOWED_DOMAINS=<optional operator-managed HTTPS allowlist>
BRAVE_SEARCH_API_KEY=<optional search access>
```

Credentials remain server-side. The model spending ledger covers model-token
usage when policy prices are configured. External search-provider charges,
network/hosting costs, document acquisition, browser infrastructure,
Ollama electricity/hardware and human effort are excluded; they are not
represented as zero-cost authorization. Configure those separately. A hard
model spending ceiling blocks this paid route when versioned model prices are
unknown.

## Additive migration and rollback

Migration marker: `20261224_university_programme_gateway`. This migration adds
only an enabled policy row for the existing tested compatible route and its
marker; it does not alter candidate, assessment, evidence or working-record
tables.

To roll back, stop the API and worker, make a private database backup, and
revert the Phase 5 code. The optional policy-row downgrade is safe only when
the seeded policy has no history, model-spending entries or route pins:

```powershell
$env:DATABASE_URL = 'sqlite:///' + 'C:\private\moveagent.db'
python -c "from backend.database import engine; from backend.migrations import downgrade_university_programme_gateway; downgrade_university_programme_gateway(engine)"
```

The downgrade refuses to remove a used or edited policy and never removes
assessment, checkpoint, evidence, QA, approval or legacy data. In that case,
leave the policy disabled and retain its audit records.

## Changed files

- `backend/model_gateway.py`, `backend/agent_loop.py`, `backend/routing.py`:
  operation declaration, schema/tool/budget enforcement, permission-first
  routing and pinned failure recovery.
- `backend/schemas.py`, `backend/research_workflow.py`:
  programme-level result, source-backed values, exact-candidate-quote checks,
  homepage deadline rejection, independent QA claims and recognition handoff.
- `backend/research_reuse.py`:
  fresh evidence-ID remapping for carried programme fields and citations.
- `backend/departments.py`, `backend/app.py`, `backend/migrations.py`:
  existing registry description and additive operation policy migration.
- `backend/tests/`:
  authorized/denied route, failed-provider recovery, PDF extraction, two
  intakes, unknown credit equivalence, generic homepage deadline rejection,
  independent QA, planned recognition handoff, safe evidence carry-forward
  and legacy workflow regressions.
- `postman/specs/model-gateway.yaml`:
  internal operation contract reference.

No frontend screen changed; the existing Departments view reads the updated
registry. Frontend typecheck, build, and desktop/mobile/keyboard checks were
therefore not applicable to this backend-only increment.

## Verification

Actual result:

- `python -m pytest backend/tests -q --tb=short`:
  **74 passed, 2 skipped**.
- The focused university evidence/carry-forward, gateway and coordination
  tests passed as part of that suite.
- The generated, synthetic programme PDF was actually parsed by the existing
  PDF extractor. Its programme-specific source excerpt and retrieval timestamp
  were attached to two separate intake options.

Simulated or not exercised:

- Provider authorization, route denial, provider failure, checkpoint resume,
  independent QA and policy rollback used synthetic data/provider doubles and
  temporary test databases; none was an actual paid provider benchmark.
- No live university page, external search service, production database,
  real CV, application submission or external message was used.
- No performance benchmark or frontend/browser check was run.

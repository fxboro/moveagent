# Phase 4C handoff: routing, spending and director model console

## Scope

Phase 4C extends the existing Python model gateway inside `backend/`, without
creating a tenth department or a separate model service. The nine-department
registry and Phases 1-4 remain intact. The existing OpenAI-compatible route is
preserved as the active compatibility route until a director explicitly edits
and enables a policy.

The implementation adds versioned routing policies for:

- local extraction
- economical routine work
- standard research
- standard planning
- complex review
- optional visual analysis

Only tested existing-compatible combinations are enabled. Planned unassigned
policies remain visible and disabled.

## Routing contract

Resolution is deterministic:

1. Data permissions
2. Required operation capabilities
3. Remaining daily/monthly budget
4. Model preference

QA remains on the existing independent `verify`/Quality Assurance context.
Research, planning, intake and drafting keep their existing operation and
checkpoint semantics. Planned routes do not receive handlers or assignments.

The compatible route uses configurable `OPENAI_MODEL` while preserving
`gpt-4o` as the compatibility default. Providers are not assumed compatible
from an OpenAI-style endpoint. Provider readiness requires a tested protocol,
model and configured access. Ollama remains loopback-only.

## Spending contract

The migration adds:

- versioned routing policies and policy history
- one daily/monthly/hard spending ceiling
- an atomic reservation/reconciliation ledger keyed by attempt
- operational provider usage and latency metadata

Before a billable attempt, MoveAgent reserves the estimated cost. Retries use
the existing checkpoint attempt identity and do not create duplicate ledger
usage. Actual input, cached input and output tokens are reconciled where usage
is returned. Missing usage is recorded conservatively as unresolved.

No spending authorization is assumed. If a hard ceiling is enabled and a route
has no versioned input/output price, the route is blocked. `moveagent` does not
claim external web/tool cost, Ollama hardware/electricity cost, taxes or provider
account minimums. These are reported as excluded costs.

## API and UI

The director console is available in the existing frontend as **Model settings**:

- provider readiness
- task mappings
- routing reasons
- data classes and local/cloud fields
- budget remaining
- usage and latency
- unresolved charges and errors
- synthetic field-name-only dry run
- policy edits, version history and snapshot rollback

Credentials remain server-side environment configuration.
Telemetry records provider/model, operation, department, tokens, latency, status
and error code, never candidate field values or transcripts.

## Migration and rollback

Migration: `20261223_routing_spending`.

Before rollback, stop the API and worker and drain or deliberately preserve
unfinished assignments and checkpoints. Make a private SQLite backup, then run:

```powershell
$env:DATABASE_URL = 'sqlite:///' + 'C:\private\moveagent.db'
python -c "from backend.database import engine; from backend.migrations import downgrade_routing_spending; downgrade_routing_spending(engine)"
```

The downgrade rejects running departmental work and drops only:

- `model_routing_policies`
- `model_policy_history`
- `spending_ceilings`
- `model_spending_ledger`
- `model_usage`

The rollback marker is removed. Existing candidates, assessments, pins,
checkpoints, facts, evidence, approvals and Phase 1-4 tables are preserved.
Export policy and spending history privately before downgrade if needed.

## Configuration

Private backend settings:

```text
MOVEAGENT_DATA_POLICY=cloud_authorized
OPENAI_MODEL=gpt-4o
OPENAI_API_KEY=<server-side-only>
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3.5:4b
OLLAMA_NUM_CTX=4096
```

Daily and monthly ceilings are configured in the director console or through
`POST /model-settings/spending`. Unknown prices under a hard ceiling block paid
routes rather than guessing.

## Phase 5 adapter handoff

Supported neutral interface:

- `ModelContext`: operation, department, candidate/assessment/profile/assignment,
  and demo/live mode
- `ModelRoute`: provider, model, protocol, policy version and endpoint fingerprint
- `ModelRequest`: context, route, typed messages, tools and tool choice
- `ModelResponse`: typed assistant message, one tool call and usage

Task identifiers:

- `intake`
- `chief_plan`
- `research`
- `verify`
- `draft`
- `legacy`
- `local_extraction`
- `economical_routine`
- `standard_research`
- `standard_planning`
- `complex_review`
- `visual_analysis`

A future adapter must validate protocol, schema, tool choice and capabilities
before send. It must not replay an OpenAI transcript into another protocol.
Retained compatible checkpoints remain pinned until director/configuration
reviewed rollback or switch.

## Verification

Actual results:

- Backend routing/gateway subset: **14 passed**
- Complete backend suite: **69 passed, 2 skipped**
- Frontend `npm run typecheck`: passed
- Frontend production build: passed, first-load JS **113 kB**
- API spec syntax lint: no issues
- Browser loopback synthetic check:
  - desktop 1440 px no document overflow
  - 390 px no document overflow
  - 320 px no document overflow
  - Model settings dry-run preview activated with keyboard focus and Enter
  - zero sampled console errors

Focused tests cover local and cloud policy resolution, denied cloud requests,
independent QA routing, policy edit/rollback, concurrent budget exhaustion,
unknown hard-ceiling pricing, unresolved ledger charges and retry reuse.

The following were simulated rather than benchmarked:

- local Ollama adapter provider simulation and missing-model status
- OpenAI-compatible provider test doubles
- concurrent spending reservation
- configuration rollback
- resumed checkpoints
- provider-failure isolation

No paid provider call, real CV, external submission or production database write
was used.

# Phase 4A handoff: model gateway

## Baseline and scope

Before editing, the worktree was clean and synchronized at `64c11eb`. The visible
workspace session list showed only this session. Phase 3/4 handoffs, instructions,
inference paths, migrations and tests were inspected; the isolated baseline was
**49 passed, 2 skipped**. Existing records, legacy flows and approval history were
not reset or modified.

The gateway is a Python module in the existing backend, not a department or
service. It preserves `AGENT_MODE=demo` by default and the existing OpenAI
`gpt-4o` chat-completions protocol in live mode. No new production model, local
model, pricing system or department policy console is implemented.

## Inference map and contract

| Path | Operation/context | Gateway behavior |
| --- | --- | --- |
| Candidate Intelligence intake | `intake`, candidate-intelligence assignment | Required tool choice; only assigned intake tools plus `finish_stage`. |
| Chief plan in intake assignment | `chief_plan`, same assignment | Required `finish_stage` only; no Candidate Intelligence tools. |
| Existing Phase 3 planning | `chief_plan`, research assignment or unscoped run | Existing authorized tools remain unchanged. |
| Specialist research | `research`, research assignment | Existing read-only/source tools and evidence receipts. |
| QA | `verify`, QA assignment or unscoped run | Existing separate evidence grants and mechanical verification. |
| Approved research drafting | `draft`, assessment context without department assignment | Existing director-approved options and evidence only. |
| Legacy score, match and drafting | Their forced function names, candidate context without assessment/assignment | Exactly the requested forced function; legacy human approval remains mandatory before drafts. |

[model_gateway.py](../backend/model_gateway.py) defines typed `ModelContext`,
`ModelRoute`, `ModelTool`, `ToolChoice`, `ModelRequest`, `ModelToolCall` and
`ModelResponse` contracts and the actionable `GatewayError` with a stable `code`.
The OpenAI adapter validates supported choices, unique tools and token limits
before sending; maps the neutral tool contracts to the existing SDK request;
normalizes one tool call and total token usage; and sanitizes provider errors.
It preserves call IDs, required versus forced choice, `parallel_tool_calls=False`,
existing temperatures and timeouts, and `finish_stage` validation by the caller.
HTTP redirects are disabled so a pinned request cannot be forwarded to another
provider. Injected real OpenAI clients must also disable redirects; test doubles
remain supported.
The durable loop reserves/reconciles the existing shared budget and executes tools
and replays receipts; the gateway does not grant permissions or make decisions.

Existing transcript messages remain in their pinned OpenAI protocol format to
preserve exact replay semantics. The typed tool/request/response boundary does not
make those transcripts portable: a future provider adapter must not replay them
to another provider or assume wire compatibility. Legacy forced calls do not
have durable checkpoints or assessment budgets; the gateway returns usage when
available but does not invent legacy usage history.

Trusted code resolves operation, department, candidate, assessment, profile
version and assignment. The Chief's operation differs from intake even when both
share the same assignment. Unscoped legacy/drafting calls are explicit rather
than assigned to a fabricated department. A stale assessment/profile is rejected.
The existing model-inaccessible director approval, facts, source freshness,
evidence checks, tool permissions and budgets remain authoritative.

## Configuration and safe resume

Set these in the existing private `backend/.env`, not in source control:

| Variable | Default | Behavior |
| --- | --- | --- |
| `AGENT_MODE` | `demo` | Demo makes no provider calls; `live` retains existing OpenAI behavior. |
| `OPENAI_API_KEY` | unset | Required for an owned live OpenAI client; never returned by health. |
| `MODEL_GATEWAY_ADAPTER` | `gateway` | `compatibility` selects the same legacy-compatible OpenAI request adapter as an operational rollback switch. It does not bypass route, privacy or approval guards. |
| `MODEL_GATEWAY_CLOUD_ACCESS` | `allowed` | `blocked` prevents gateway model calls and resumed tool execution. This is a **model-call guard only**, not a network-wide local-only privacy policy. |
| `MODEL_BIND_LEGACY_DEFAULT` | `0` | Set to `1` only after verifying that an old unpinned checkpoint used the default OpenAI endpoint and the current original organization/project. Remove/reset the setting after the reviewed recovery. |

`OPENAI_BASE_URL`, `OPENAI_ORG_ID` and `OPENAI_PROJECT_ID` are included in a
one-way route fingerprint, not saved in plaintext in the pin. A changed endpoint,
organization or project blocks resume before sending a transcript. For an
injected OpenAI client, the actual client endpoint/account is fingerprinted.
The allowed tool set is also pinned: changed permissions pause the checkpoint
instead of replaying old tool results under different grants. Call IDs cannot
reuse a receipt for different arguments. The compatibility selection does not
change the pinned provider or transcript.

Prior releases did not record endpoint/account identity. Therefore an existing
unfinished checkpoint without a pin is **not silently assumed safe**: it pauses.
Only after verifying its original route was the default endpoint and its original
organization/project match the present configuration may the director set
`MODEL_BIND_LEGACY_DEFAULT=1` and retry. A configured custom `OPENAI_BASE_URL`
or a custom injected endpoint remains blocked for unpinned old checkpoints:
the previous endpoint cannot be proven from stored data. If the origin is
unknown, leave the checkpoint paused and review a fresh assessment; never guess
or copy the transcript to another provider. Completed old checkpoint results are
read as before without a provider call.

The gateway enforces the current model-access switch each iteration. It is not
Phase 4B's local-only/cloud/hybrid boundary: research search, page retrieval,
URLs, logs and other network activity are not governed by this switch. Existing
allowlisting and search privacy safeguards still apply. Live mode still sends
authorized profile text to OpenAI under the pre-existing behavior.

## Storage, migration and rollback

Migration **`20261217_model_gateway`** creates `model_route_pins`, keyed to the
existing model-stage checkpoint. It stores provider, model, protocol, policy
version, endpoint/account fingerprint, allowed tool names and operation/department/
candidate/assessment/profile/assignment/mode context. The new checkpoint and its pin are
committed together before any model request. Deterministic non-model
`carry_research` checkpoints do not have a model route. Existing checkpoints,
facts, sources, receipts, budgets, assignments, approvals and dossiers are not
backfilled, rewritten or deleted by upgrade.

For an operational rollback, set `MODEL_GATEWAY_ADAPTER=compatibility` and restart
the single local service; it uses the same OpenAI adapter and retains pins and
all guards. This is not a switch to an older model or to a second provider.

For code/schema rollback:

1. Pause dispatch, stop the API and all workers including any unscoped drafting.
   Drain or explicitly preserve unfinished checkpoints. Make a private, consistent
   SQLite backup and privately export `model_route_pins` if future recovery needs it.
2. Verify all resumable transcripts belong to the exact original compatible
   provider/account/endpoint; older code cannot enforce route pins or the new
   gateway cloud-access switch. Do not resume uncertain transcripts on old code.
3. Using Phase 4A code and the intended private database, run:

   ```powershell
   $env:DATABASE_URL = 'sqlite:///' + 'C:\private\moveagent.db'
   python -c "from backend.database import engine; from backend.migrations import downgrade_model_gateway; downgrade_model_gateway(engine)"
   ```

4. Roll application code back before restarting; otherwise startup recreates the
   table. Do not roll back earlier phase migrations. The downgrade rejects running
   departmental assignments, drops only pins and its marker, and preserves the
   underlying checkpoints and all Phase 1-4 records. Stopping unscoped work is an
   operator responsibility because it has no departmental assignment.

## API contract

`GET /health` keeps `status`, `mode` and `model`, and adds `model_readiness`:
`demo`, `ready`, `missing_credentials`, `blocked` or `configuration_error`.
`ready` means only that local settings permit an attempt and a key exists; it
does not attest provider access, network connectivity, quota or model availability.
No provider request is made by health. See [design spec](../postman/specs/model-gateway.yaml),
[complete OpenAPI](openapi.json) and [API contract](api-contract.md).

## Reproducible verification

All tests use temporary SQLite and synthetic data; no real CV, live database or
paid provider call is needed:

```powershell
python -m pytest backend\tests -q
python -m pytest backend\tests\test_model_gateway.py -q
```

The synthetic gateway provider exercises intake -> Chief -> research tools and
receipts -> QA -> director gate -> approved drafting, and legacy forced calls ->
approval -> drafting. Tests also cover denied Chief/approval tools, demo zero
provider calls, malformed output, unsupported requests, timeout with reserved
budget retained, missing credentials, replay after receipt commit, stale profile,
changed route, blocked redirects and model access, explicit old-checkpoint binding and
compatibility switch. No test provider executes a paid request.

Optional real SDK transport can be tested using the local-only Postman simulation:

```powershell
postman simulation run postman\simulations\research\research.sim.yaml --port 4012 --no-history --output ndjson
# In another terminal, with the simulation ready:
$env:MOVEAGENT_SIMULATION_URL = 'http://127.0.0.1:4012/openai/v1'
python -m pytest backend\tests\test_transport.py -q
```

Stop the simulation afterward. For the health collection, start a separate API with
`AGENT_MODE=demo` and a **new temporary** `DATABASE_URL`, listening on loopback
port 8013; then run:

```powershell
postman collection run postman\collections\model-gateway
```

## Actual results and limitations

- Baseline: **49 passed, 2 skipped**. Final suite: **58 passed, 2 skipped**,
  one existing Starlette/httpx deprecation warning. The two optional SDK
  transport tests were separately run against the local simulation: **2 passed**.
- Design spec and generated OpenAPI syntax lint passed, and the saved OpenAPI
  matched `app.openapi()`. Collection lint found one request, zero errors/warnings.
- Local Postman run (signed out; no cloud publication):

  ```text
  ---------------------------------------------------------------------
  |                         |           executed |             failed |
  --------------------------+--------------------+---------------------
  |              iterations |                  1 |                  0 |
  --------------------------+--------------------+---------------------
  |                requests |                  1 |                  0 |
  --------------------------+--------------------+---------------------
  |            test-scripts |                  1 |                  0 |
  --------------------------+--------------------+---------------------
  |      prerequest-scripts |                  0 |                  0 |
  --------------------------+--------------------+---------------------
  |              assertions |                  1 |                  0 |
  ---------------------------------------------------------------------
  | total run duration: 836 ms                                        |
  ---------------------------------------------------------------------
  | total data received: 71 B (approx)                                |
  ---------------------------------------------------------------------
  | average response time: 29 ms [min: 29 ms, max: 29 ms, s.d.: 0 us] |
  ---------------------------------------------------------------------
  ```

- Initial synthetic drafting fixtures violated the existing minimum output length;
  lengthening fixture text resolved the tests without changing production gates.
  A later assertion needed updating after the gateway error wording was refined.
- Pylance reports no error in the new gateway module. Legacy modules, including
  the changed integration paths, still report editor diagnostics involving
  SQLAlchemy `Column` declarations and optional session results; a workspace-wide
  type cleanup was outside this increment.
- No UI changed, so frontend build or browser checks were not run. No paid calls,
  public deployment, candidate messages, submissions or working-database changes
  were made. Live OpenAI behavior, actual provider access and a broader local-only
  privacy policy were not tested.

## Files and next increment

- [model_gateway.py](../backend/model_gateway.py): typed contracts, policy checks,
  route identity, readiness and OpenAI/compatibility adapter.
- [agent_loop.py](../backend/agent_loop.py), [agents.py](../backend/agents.py):
  durable/legacy gateway integration, trusted context and unchanged tool gates.
- [models.py](../backend/models.py), [migrations.py](../backend/migrations.py),
  [app.py](../backend/app.py), [schemas.py](../backend/schemas.py):
  additive pins, lifecycle, typed health response.
- [test_model_gateway.py](../backend/tests/test_model_gateway.py),
  [test_intelligence.py](../backend/tests/test_intelligence.py),
  [test_coordination.py](../backend/tests/test_coordination.py),
  [test_transport.py](../backend/tests/test_transport.py): synthetic gateway,
  stage permissions, old-checkpoint recovery and local transport coverage.
- [example configuration](../backend/.env.example), [README](../README.md),
  [agent research](agent-research.md), [API contract](api-contract.md),
  [verification](verification.md), [OpenAPI](openapi.json),
  [gateway spec](../postman/specs/model-gateway.yaml),
  [health collection](../postman/collections/model-gateway/),
  [infrastructure roadmap](antigravity-phase-4-model-infrastructure.md) and this handoff.

Phase 4B can reuse the typed tool/request/response boundary, trusted operation
context, pin-and-pause recovery and existing approval gates. It must add a genuine
local adapter and an outbound privacy boundary; the 4A cloud-call switch alone
is insufficient. Stop here: 4B/4C were not implemented.

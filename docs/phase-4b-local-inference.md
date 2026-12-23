# Phase 4B handoff: local inference and privacy boundary

## Baseline and scope

Phase 4A remains the compatibility OpenAI gateway. This increment adds an
optional loopback Ollama adapter for one narrow Candidate Intelligence
extraction task. It does not add a department, model server process, pricing,
spending controls or a full local agent loop.

The default remains `MOVEAGENT_DATA_POLICY=cloud_authorized`, preserving the
existing live OpenAI behavior. Demo mode makes no provider calls.

## Local adapter

- Default endpoint: `http://127.0.0.1:11434`
- Default evaluation model: `qwen3.5:4b`
- Default context: `4096`
- Concurrent local extraction requests: serialized with a single lock
- Ollama HTTP redirects are disabled
- The app starts without Ollama
- MoveAgent does not install Ollama or pull models

The extraction adapter proposes only:

- education
- subject_credits
- experience
- languages

It never proposes career goals or court, immigration, eligibility or verification
facts. Exact source quotes and character offsets are verified against the
authorized CV text locally. Values must occur in the quote. Long text is chunked
with source offsets and coverage is reported as complete or incomplete.

The result remains a `FactProposal`. Accepting a proposal later records a
self-reported statement; it does not verify the document or replace an existing
verified fact.

## Privacy policy

`MOVEAGENT_DATA_POLICY` supports:

- `cloud_authorized`: existing 4A behavior remains unchanged
- `local_only`: no OpenAI calls, external tools, web search, page retrieval or
  outbound retry; only the loopback local extractor is available
- `hybrid`: local extraction is performed locally and cloud stages receive a
  redacted projection. Raw CV text, private notes, document text and prior local
  transcripts are removed. External web/search/page/tool stages are currently
  disabled instead of silently permitting extra outbound access

The guard is applied before model calls and before tool execution. A timeout
does not broaden permissions or authorize a retry outside the selected policy.

## API and UI

`GET /health` reports the privacy policy and local Ollama readiness:

- `available`
- `missing_model`
- `unavailable`
- `configuration_error`

`POST /candidates/{cid}/intelligence/local-extract` creates exact local fact
proposals for an active assessment. Cloud-authorized policy disables the route.
Missing Ollama, malformed output and outages return actionable HTTP 503 blockers.

The existing header and candidate-intake dialog show the active policy and setup
recovery instructions. No new department or separate model service was added.

## Configuration

Configure these private settings in `backend/.env`:

```text
MOVEAGENT_DATA_POLICY=cloud_authorized
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3.5:4b
OLLAMA_NUM_CTX=4096
```

Model names and the loopback endpoint are configurable. A custom non-loopback
Ollama endpoint is rejected.

## Verification

Final backend suite: 64 passed, 2 skipped, one existing Starlette/httpx
deprecation warning.

Frontend typecheck and Next.js production build passed. Production first-load
JavaScript remained 110 kB.

Browser checks used a synthetic isolated demo at 1440, 390 and 320 px. The
local-only header/blocker was visible, the intake dialog opened, Tab/Escape
keyboard operation worked, focus restored to the trigger, and no horizontal
document overflow was observed. Native screen-reader and real browser-zoom
certification were not performed.

No Ollama runtime was installed or pulled. The local-extraction tests used
synthetic data and MockTransport; no paid, real-CV or external-provider traffic
was performed.

## Rollback

Stop the API and worker. No new SQLite migration or table is added by 4B.

1. Remove or reset `MOVEAGENT_DATA_POLICY`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`
   and `OLLAMA_NUM_CTX`.
2. Set `MOVEAGENT_DATA_POLICY=cloud_authorized` to restore 4A behavior.
3. Roll application code back to the Phase 4A commit if needed.
4. Use the private database backup and existing 4A rollback procedure for 4A
   checkpoint pins if rolling back that increment as well.

Local fact proposals remain ordinary Phase 4 fact proposals. Rollback does not
delete accepted/rejected proposals or earlier assessment records.

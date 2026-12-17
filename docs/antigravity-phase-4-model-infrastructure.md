# MoveAgent | Model infrastructure after Phase 4

Increment 4A is implemented; see the [4A handoff](phase-4a-model-gateway.md)
for actual behavior, validation and safe legacy-checkpoint recovery. Increments
4B and 4C below remain planned.

Use this insert between the Phase 4 handoff and [Phase 5](antigravity-moveagent-phase-3-onward.md). Keep the original numbering. Paste the common brief and 4A together. Run 4B and 4C individually after reviewing the preceding handoff. Include the common brief again in a fresh chat.

## Common brief

```text
Work in C:\Developments\moveagent. Read AGENTS.md, docs/phase-4-candidate-intelligence.md, docs/phase-3-coordination.md, the current tree and relevant tests. Check for concurrent edits. Preserve Phases 1–4, working records, legacy flows and current uncommitted changes. Implement only the requested increment. Reuse existing FastAPI, SQLite, Next.js and the nine-department registry. This gateway is a Python module inside the backend, not a tenth department or separate service.

Use isolated synthetic data, temporary databases and provider simulations. No paid calls, real CVs, external submissions or changes to the working database during verification. Follow repository API and frontend guidance. Use additive migrations with a rollback plan. Run relevant backend regressions and, for UI changes, typecheck, build and test desktop, mobile and keyboard operation. Document actual results, skipped checks, configuration, changed files and rollback. Stop after the increment.
```

## 4A — Introduce a gateway without changing model behaviour

```text
Map all current inference paths, including backend/agent_loop.py run_loop, backend/agents.py function_call, intelligence.py, research_workflow.py and app.py health. Baseline the existing tests. Create a provider-neutral gateway with a typed request, response and error contract plus an OpenAI adapter. Keep the existing deployment's model and mode as the compatibility defaults. Do not select a new production model yet.

Replace direct provider calls in both the durable loop and the legacy forced-function path. Preserve the injected test client seam. The gateway handles provider transport, supported parameters, response normalization and usage reporting. Keep assignment validation, tool execution, receipt replay, schema validation, evidence checks, director approval and existing shared run limits in their owning code. Never allow the model to choose its provider, tools or permissions.

Resolve department, operation, assessment, profile version and assignment from trusted application state. Handle unscoped legacy and drafting calls explicitly. Phase 4 can run the Chief's plan inside an intake assignment. Route by operation as well as department. Do not grant the Chief extra tools. Preserve tool-call IDs, the single-call constraint, required vs forced function selection and finish_stage semantics. Reject unsupported features before sending data.

Persist the chosen provider, model, protocol and policy version with each new checkpoint. Bind existing in-flight checkpoints to their original compatible configuration. On resume, enforce current privacy restrictions and reuse the pinned configuration or pause safely. Never replay a transcript to another provider automatically. Make health reporting accurate without exposing keys, triggering paid probes or breaking clients.

Demonstrate intake → Chief plan → research → verification → director gate, plus the legacy path and approved drafting using simulated providers. Check malformed replies, denied tools, timeout, restart after receipt commit, stale profile and missing credentials. Demo must make zero provider calls. No duplicated tool effects or budget resets. Provide a rollback switch to the compatibility adapter.
```

## 4B — Add local inference with a strict privacy boundary

```text
Add an optional Ollama adapter for local extraction and classification. Start with qwen3.5:4b as an evaluation candidate on the 16 GB Intel UHD machine. Make the model configurable. Begin with one concurrent request and a modest context limit. Detect model availability and report setup instructions when absent. Do not silently install system software, pull models or switch the active configuration. Allow the existing app to start without Ollama.

Pilot a narrowly scoped Candidate Intelligence task that proposes qualification, experience and language facts with exact source references. Keep human verification and contradiction handling intact. Use a typed extraction schema. Do not give the local extractor browser tools or require it to run the full agent loop. Validate each quote against the authorized input. Chunk long documents with source offsets and surface incomplete coverage.

Implement local-only, cloud-authorized and hybrid policies. Enforce policy at the outbound boundary for models, web search, page URLs, tool results, retries and logs. Local-only processing uses a loopback endpoint, approved locally installed models and no cloud relay, redirects or external tools. Hybrid cloud stages receive only explicitly authorized fields through an allowlisted projection. Never send raw CVs, private notes, document text or prior local transcripts by default. Handle quote verification locally using fact IDs. Keep incomplete or uncertain redactions local. If an operation cannot run under the selected policy, return a visible blocker with a recovery action. A timeout must never expand permission.

Test synthetic German and English profiles, conflicting claims, long input, a missing model, malformed JSON, prompt injection and a local outage. Insert unique synthetic identifiers and capture outbound test traffic to prove they cannot escape. When the runtime is present, measure extraction accuracy, unsupported facts, peak memory and latency on this machine. Distinguish simulated checks from real local benchmarks. Leave unsupported routes disabled.
```

## 4C — Department routing, spending controls and a director console

```text
Add versioned routing policies by operation and department. Support local extraction, economical routine work, standard research and planning, complex review and optional visual analysis. Validate model availability, protocol, schema and tool capabilities against current provider documentation and configured access. Keep model IDs configurable. Never assume a model is compatible because the provider offers an OpenAI-style endpoint. Enable only tested combinations. Retain the existing compatible route until the director explicitly switches.

Resolve routes in this order: data permissions, required capabilities, remaining budget, then model preference. Use separate review context for QA. Keep deterministic checks and human decisions authoritative. For planned departments, show unassigned policies without enabling handlers. Extend the existing registry and Departments view.

Provide a Model settings screen showing provider readiness, task mappings, data allowed to leave the machine, routing reasons, budget remaining, usage, errors and latency. Add a dry-run preview using synthetic input. Show which fields would be sent without displaying their values. Allow policy edits, version history and rollback. Keep credentials server-side. Record only operational metadata in telemetry.

Reuse run limits and add optional daily and monthly spending ceilings. No assumed spending authorization. Reserve estimated cost atomically before every billable attempt, including retries. Reconcile with actual input, cached input and output usage and versioned prices. Prevent double counting on retries. Track unresolved charges conservatively. If a hard spending ceiling applies and pricing is unknown, block that paid route. Include external tool costs or state clearly which costs are excluded. Show local usage separately.

Demonstrate a local extraction, an authorized planning request, a denied cloud request, budget exhaustion under concurrent requests, independent QA, configuration rollback and a resumed checkpoint. Show that the same synthetic case cannot leak between providers on failure. Report which paths were simulated and which were actually benchmarked. Publish a local handoff for Phase 5 with the supported adapter interface, task identifiers and regression results.
```

## Add this instruction to Phase 5 and later department prompts

```text
Register each new model operation through the shared MoveAgent gateway. Declare the minimum input fields, required capabilities, output schema, permitted tools, budget and failure behaviour. Reuse the Chief's assignment queue and existing approval gates. No direct provider SDK calls in department handlers. Test the authorized route, a denied route and recovery from failure.
```

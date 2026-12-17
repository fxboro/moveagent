# API contract

The FastAPI OpenAPI contract is at http://127.0.0.1:8000/openapi.json and the interactive documentation at /docs. Next.js forwards /api/* to FastAPI /*.

New intake defaults to `workflow: "research"`. Explicit `workflow: "legacy"` retains the previous ten-university workflow for compatibility. Existing candidates are unchanged.

Research state machine: queued → researching → verifying → awaiting_approval → approved → drafting → completed. Insufficient evidence leads to needs_review; failures lead to failed. Demo produces a labelled route-plan illustration without fabricated sources and stops at needs_review.

`GET /candidates/{id}` additionally returns nullable `research` (for the active assessment, or a specific read-only historical assessment when `?assessment_id={run_id}` is supplied), `assessments` (versioned assessment history for this candidate), nullable `assessment_comparison` (concise before/after diff and recheck items when two or more assessments exist), `case_record` (structured versioned `facts`, append-only `timeline`, and outstanding `questions`), and assessment-scoped `intelligence` (brief, proposals and route dependencies). Raw prompts and tool arguments are not returned.

`GET /case-inbox` returns a lightweight, read-only inbox projection for all cases. It
does not return CVs, transcripts, evidence excerpts or source bodies, and one request
contains the queue counts and summaries needed for every row. Cases include the
workflow (`research` or `legacy`), conditional recommended tracks, responsible role,
last activity, primary blocker, all classified issues, next action, and nullable
operator-recorded due date. A case has exactly one primary queue.

Queue precedence is `failed_jobs`, blocking `missing_information`, `my_decisions`,
`agents_working`, then `drafts_ready`. A technical failure always counts in
`failed_jobs`. Expired evidence or a case with no approval-ready evidence counts in
`missing_information` before `my_decisions`. Secondary missing facts, unavailable
alternatives or limitations remain visible but do not reclassify a research case that
still has source-supported options ready for review. An approval-ready research or
legacy case counts in `my_decisions`.
Running assessment or drafting work counts in `agents_working`; completed dossiers
count in `drafts_ready`. A case may expose several issue codes without appearing in
more than one queue. This precedence is informational only: loading the inbox never
retries, restarts, approves or otherwise mutates workflow state.

Issue codes distinguish `missing_candidate_fact`, `missing_source`,
`expired_evidence`, `demo_limitation` and `technical_failure`. `responsible_role`
is nullable; clients display null as `Unassigned`. Next-action codes are
`review_research`, `review_legacy`, `refresh_research`, `retry`, `monitor` and
`open_drafts`.

`POST /candidates/{id}/research/approve` accepts `option_ids` (1–10 distinct IDs), `acknowledge_uncertainty: true`, `review_note` (10–3000 characters), and optional binding fields `assessment_id` and `profile_version`. Only source-supported options belonging to this candidate and active assessment can pass; evidence must be no more than 24 hours old, and outdated assessments or mismatched `assessment_id`/`profile_version` return `409`. Prior assessment approvals never unlock a newer revision. Exact-quote validation references both intact `raw_cv_text` and authorized versioned facts for that assessment's `profile_version`.

`POST /candidates/{id}/retry` resumes an **unchanged** failed research checkpoint without resetting budgets or re-running completed tools. If candidate facts changed after failure (`is_outdated` or `profile_version` mismatch), retry returns `409` and requires explicit reassessment. `POST /candidates/{id}/assessments/reassess` (also aliased by `POST /candidates/{id}/research/restart`) creates a new versioned `ResearchRun` bound to the current `profile_version` with a fresh budget, preserving prior evidence, checkpoints, tool executions, approvals and dossiers as read-only history. Allowed from failed, needs_review, rejected, awaiting_approval or completed.

### Candidate memory

- `GET /candidates/{id}/case-record` returns structured versioned `facts` (`education`, `subject_credits`, `experience`, `languages`, `career_goals`, `location_preferences`, `funding`, `offer_details`), append-only `timeline`, and outstanding `questions`, strictly scoped to candidate `{id}`.
- `POST /candidates/{id}/facts` (`201`) and `POST /candidates/{id}/facts/{fact_id}/correct` (`201`) append or supersede facts without modifying `raw_cv_text`, increment `profile_version`, and mark active assessments outdated. Self-reported origins cannot be marked `verified_document` (`422`); `verified_document` requires `origin: "verified_document"` and an exact `source_quote` (`422`). Unknown values (`value: null`, `verification_state: "unknown"`) are explicitly allowed.
- `POST /candidates/{id}/questions/{qid}/answer` (`200`) resolves an open missing-information question for `{id}` and records or supersedes the linked fact.
- `GET /candidates/{id}/assessments/compare` returns `facts_changed`, tracks/options/eligibility diffs, and explicit `recheck_items` between two assessments belonging to `{id}` (`404` for cross-candidate IDs). `GET /candidates/{id}/export/{pdf|docx}` accepts optional `?assessment_id={run_id}`.

### Chief of Staff and departments (Phase 3)

New research intake and versioned reassessment now enqueue persisted assignments
before waking one bounded local worker. Candidate, profile and assessment identifiers
are unchanged. Existing research without assignments and the separate legacy workflow
keep their existing paths; historical records are not automatically dispatched.

| Method | Path | Contract |
|---|---|---|
| GET | /departments | Exactly nine registry entries with permissions, enabled state, owner, queue metrics and dispatcher state |
| GET | /departments/{department_id} | Role, assignments and ordered assignment events; 404 for an unknown role |
| POST | /dispatch/control | `{"action":"pause"}` or `{"action":"resume"}`; persisted state, 200; resume wakes the worker |
| POST | /candidates/{cid}/assignments | Repeat-safe dispatch for the current unchanged queued assessment; 202 with the existing/new assignment; 404/409 |
| POST | /assignments/{assignment_id}/actions | `{"action":"retry"}`, `{"action":"resume"}` or `{"action":"cancel"}`; 200 or 404/409 |

These are trusted local director APIs, not model tools. There is no public-user
authentication. In-process agent execution is explicitly forbidden from invoking
director controls (403). Do not expose the API or frontend proxy beyond loopback.
Extra action payload fields, including actor or permission overrides, are rejected (422).

Assignments contain `owner`, objective, candidate/business scope, mode, assessment
and profile version, permitted fact/evidence IDs, dependencies, priority, nullable due
date, shared budget ceilings, state, attempts/limit, result, blocker, next action and
timestamps. Leases/tokens and raw candidate/source bodies are not API output.
`can_retry` and `can_resume` reflect state, current scope, remaining attempts and budget.
Completed QA with missing information requires versioned reassessment, not replay of
its final checkpoint. `active_count` counts queued/running work; `blocked_count`
counts blocked/failed/waiting-for-information work. Oldest pending includes human review.

States and legal transitions:

- queued -> running, blocked, cancelled
- running -> queued (expired lease), completed, waiting_for_information,
  waiting_for_review, blocked, failed, cancelled
- blocked / waiting_for_information / failed -> queued (eligible director continuation), cancelled
- waiting_for_review -> completed (existing director approval/rejection gate), cancelled
- completed / cancelled -> no further transitions

Each assessment has at most one assignment per department. Claims, scope validation,
lease renewal and writes are SQLite-serialized. Research and QA share the existing
36-step/100,000-token/600-second assessment ceiling, original transcripts and receipts;
three attempts per assignment and 18 claims per wake are the additional bounds.
Pause prevents new claims, lets already running work finish, and preserves results.
After restart use Resume dispatch or Check pending work; expired leases are recovered
on the next wake, never by starting a second persistent service. Stale workers cannot
write tools, checkpoints, results or current case state.

An assignment handoff also appends a candidate timeline event referencing its own
assessment/profile. Research completes before QA is queued. QA requests a director
decision without approving; the existing freshness, provenance, uncertainty and
approval checks remain authoritative. Approval waits for the persisted QA handoff.
Business scope is reserved separately with no candidate, assessment, fact or evidence
references; Business Development is planned and receives no work in this phase.

See [Phase 3 handoff](phase-3-coordination.md) for reproduction and rollback.

### Candidate Intelligence (Phase 4)

New research intake/reassessment starts with a `candidate_intelligence` assignment.
Previously queued Phase 3 research assignments keep their handler. Historical cases
are not backfilled. Exactly three roles are now operational: Candidate Intelligence,
the existing University Placement mixed-route adapter, and QA. Other roles stay
planned; this is not completion of the later employment or programme-research phases.

| Method | Path | Contract |
|---|---|---|
| GET | /candidates/{cid}/intelligence | Typed `candidate_id`, nullable `assessment_id`, current `profile_version`, nullable `brief`, `proposals`, `routes`; optional `assessment_id` selects case-owned history; 200/404 |
| POST | /candidates/{cid}/fact-proposals/{proposal_id}/decision | `{"action":"accept","expected_profile_version":2}` or `reject`; 200 with `proposal_id`, status, nullable `fact_id`, resulting profile version; 403/404/409/422 |

Intake tools are `read_case_document`, `propose_fact`, `detect_inconsistencies`,
`request_clarification`. Documents mean existing authorized `cv` text and
`fact:{id}` document excerpts, not arbitrary paths, URLs, another case or an upload
store. Proposed values must be exact substrings of an exact authorized source quote.
Proposal keys are assessment-scoped and repeat-safe. Proposals cannot mark themselves
verified; acceptance records only a self-reported statement. Only the director may
accept/reject. Repeated decisions, stale expected profiles and non-active assessments
return 409; a different case's proposal returns 404. Proposals targeting verified
facts cannot be accepted as replacements: use explicit director fact correction.
Director fact/question endpoints also deny in-process model execution.

The brief includes all eight fact categories as separate sections, keeping verified
documents, self-reported statements, unknowns and unaccepted proposed statements
distinct. Items carry fact/proposal IDs, document reference, exact quote and revision.
Conflicts retain fact and proposal references; questions include category,
`affected_tracks`, `decision_impact` and, after Chief selection, the existing
`CaseQuestion` ID. Questions for unselected routes are not opened. A missing initial
goal creates a director question but no research assignment.

The Chief may select only distinct sourced intake interests, with one primary track.
Each selected track stores priority, rationale, sequencing, relevant categories,
fact IDs and question IDs. The research assignment records why it was opened and
depends on the completed intake assignment. Offer-dependent conclusions remain
conditional; academic research does not depend on offer documentation.

Fact corrections still append Phase 2 revisions and make the assessment-level
approval envelope outdated. `intake_routes` separately marks **only dependent
research** `needs_refresh`, recording the changing fact and reason. Dependencies
include conservative route-relevant categories plus facts/categories actually cited
in research requirements, so a work option citing a transcript is also invalidated.
Other route states and historical artifacts remain intact. Leases still fence all
writes by outdated workers; no approval proceeds against an old profile.

An explicit versioned reassessment reruns intake/Chief planning and researches changed,
new or unsafe-to-reuse tracks. Independent completed options can be copied into
the new assessment only from the same case and mode, with valid exact excerpts,
integrity hashes and original official-source dates within 24 hours. Evidence IDs
are remapped into the new assessment; an append-only timeline event records the
old/new document and evidence IDs. Carry-forward is checkpointed for retry safety.
Unavailable tracks and stale sources are researched again. All resulting options
undergo fresh QA and require fresh director approval; no approval/dossier is copied.
The existing overall ten-option cap and shared 36-step/100,000-token/600-second
assessment budgets include intake and Chief calls. No extra per-department budget
or continuously running process is added.

See [Phase 4 handoff](phase-4-candidate-intelligence.md) for demonstrations and limits.

The routes below remain available. The ten-match rules apply only to legacy candidates.

| Method | Path | Result |
|---|---|---|
| GET | /health | Mode, model, liveness and local model configuration readiness |
| GET | /case-inbox | Lightweight case counts and all-case actionable summaries |
| GET | /dashboard | Persisted candidates and latest source checks |
| POST | /candidates/triage | Candidate profile → 202 with candidate_id; background workflow starts |
| GET | /candidates/{id} | Profile, case record, assessments, comparison, score matrix, matches, dossiers and audit events |
| GET | /candidates/{id}/case-record | Persistent structured facts, append-only timeline and outstanding questions |
| POST | /candidates/{id}/facts | Add a versioned structured candidate fact (201) |
| POST | /candidates/{id}/facts/{fact_id}/correct | Supersede a current candidate fact (201) |
| POST | /candidates/{id}/questions/{qid}/answer | Answer an open missing-information question and record a fact |
| POST | /candidates/{id}/assessments/reassess | Start a new versioned reassessment preserving prior history (202) |
| GET | /candidates/{id}/assessments/compare | Before/after comparison and human recheck items between two assessments |
| POST | /candidates/{id}/approve | Exactly ten distinct approved_ids belonging to this candidate → 202 |
| POST | /candidates/{id}/reject | Reject the waiting batch; no drafting |
| POST | /candidates/{id}/retry | Retry failed/rejected workflow; preserve prior approved choices |
| POST | /checks | Allowlisted source and institution_name → persisted portal check |
| GET | /candidates/{id}/export/{pdf\|docx} | Download completed dossier |

Unknown resources: 404. Invalid input: 422. Invalid state transitions: 409.

`GET /health` retains `status`, `mode` and `model` and adds `model_readiness`:
`demo`, `ready`, `missing_credentials`, `blocked` or `configuration_error`.
`ready` means the local configuration permits a live attempt and a key is present;
it does not probe provider connectivity, credentials, quotas or model availability.
No key, provider URL, checkpoint contents or candidate data is returned.
See the [gateway handoff](phase-4a-model-gateway.md) for its policy scope.

State machine: queued → triage → matching → awaiting_approval → approved → drafting → completed.
Rejection transitions to rejected; worker errors transition to failed. In-flight jobs become failed at process restart and can be explicitly retried. State claims are conditional database updates so duplicate requests cannot release a workflow twice. Use one Uvicorn worker; this local application does not use a distributed job queue.

Model tool calls are validated with Pydantic and only accepted for the expected function. Human approval is not exposed to the model. The legacy workflow requires all ten candidate choices; research supports selective approval. Approval is permission to draft, not an admission decision. Demo output is visibly illustrative; new Phase 4 demo scores are zero/unassessed, not suitability estimates.

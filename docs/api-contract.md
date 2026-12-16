# API contract

The FastAPI OpenAPI contract is at http://127.0.0.1:8000/openapi.json and the interactive documentation at /docs. Next.js forwards /api/* to FastAPI /*.

New intake defaults to `workflow: "research"`. Explicit `workflow: "legacy"` retains the previous ten-university workflow for compatibility. Existing candidates are unchanged.

Research state machine: queued → researching → verifying → awaiting_approval → approved → drafting → completed. Insufficient evidence leads to needs_review; failures lead to failed. Demo produces a labelled route-plan illustration without fabricated sources and stops at needs_review.

`GET /candidates/{id}` additionally returns nullable `research` (for the active assessment, or a specific read-only historical assessment when `?assessment_id={run_id}` is supplied), `assessments` (versioned assessment history for this candidate), nullable `assessment_comparison` (concise before/after diff and recheck items when two or more assessments exist), and `case_record` (structured versioned `facts`, append-only `timeline`, and outstanding `questions`). Raw prompts and tool arguments are not returned.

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

The routes below remain available. The ten-match rules apply only to legacy candidates.

| Method | Path | Result |
|---|---|---|
| GET | /health | Mode, model and liveness |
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

State machine: queued → triage → matching → awaiting_approval → approved → drafting → completed.
Rejection transitions to rejected; worker errors transition to failed. In-flight jobs become failed at process restart and can be explicitly retried. State claims are conditional database updates so duplicate requests cannot release a workflow twice. Use one Uvicorn worker; this local application does not use a distributed job queue.

Model tool calls are validated with Pydantic and only accepted for the expected function. Human approval is not exposed to the model. All ten candidate choices must be approved by the user; approval is permission to draft, not an admission decision. Demo scores are fixed fixtures, visibly labelled throughout the application.

# MoveAgent | Antigravity implementation prompts

Open C:\Developments\moveagent in Antigravity. Paste the standing brief once, then run one numbered prompt at a time in the same conversation. Include the standing brief again in a new conversation. Each prompt asks for a working change. Review its demonstration before starting the next one.

## Why this sequence

Based on the [host’s episode notes and chapters](https://www.youtube.com/watch?v=oYPrhYiPaMY) for Greg Isenberg’s interview with Kenshi Arasaki. The review uses the published notes and summaries, not a complete audio transcript. The placement examples and technical choices below are recommendations for MoveAgent.

| Episode | Adaptation for this practice |
|---|---|
| [03:08 Department structure](https://youtu.be/oYPrhYiPaMY?t=188) | Give each case an owner, a deliverable and a next decision. |
| [04:51 Trust and feedback](https://youtu.be/oYPrhYiPaMY?t=291) | Record why a recommendation failed and test the correction before reuse. |
| [08:09 Department memory](https://youtu.be/oYPrhYiPaMY?t=489) | Separate candidate facts, case history and approved practice guidance. |
| [11:38 Designing agents](https://youtu.be/oYPrhYiPaMY?t=698) | Interview the consultant before adding a new specialist. |
| [20:15 Coordination](https://youtu.be/oYPrhYiPaMY?t=1215) | Use the existing dashboard as the single place to assign, review and follow up. |
| [22:49 Operating costs](https://youtu.be/oYPrhYiPaMY?t=1369) | Track effort, errors and outcomes before authorizing more automation. |
| [33:14 Distribution](https://youtu.be/oYPrhYiPaMY?t=1994) | Turn repeated questions into reviewed client education once the service workflow works. |

## Standing brief

```text
Work only inside C:\Developments\moveagent. Read AGENTS.md, README.md, docs/agent-research.md, docs/api-contract.md and relevant source before editing. Check git status and preserve existing uncommitted work. Verify assumptions against the actual code. Implement only the requested phase end to end, including UI, persistence, tests and documentation. Do not stop at a plan.

Retain Next.js 14, FastAPI, SQLite, direct OpenAI function calling, single-user operation, the existing MoveAgent design and legacy records. Follow project Modern Web Guidance, accessibility and Postman instructions. Use reversible migrations and an isolated test database with synthetic profiles. Never reset the working database. Keep secrets, CVs and personal data out of Git, shared lessons, logs and external search. No live paid tests, cloud publishing, external messages, payments or applications.

Preserve evidence ownership, freshness checks, tool permissions, retry budgets and human approval. Recommendations remain conditional. Separate source requirements, candidate statements, verified documents and unknowns. Never infer legal eligibility or guarantee placement. Keep demo fixtures clearly labelled and unable to authorize live actions.

For every phase, run relevant backend tests, update API contracts when changed, run frontend typecheck and production build when affected, and check desktop, narrow mobile and keyboard operation with synthetic data. Report changed files, migration and rollback steps, exact checks passed, unverified items and a short demonstration I can reproduce. Stop at the phase boundary.
```

## Phase 1 — A working case inbox

```text
Replace the overview’s dependence on the candidate dropdown with an actionable case inbox. Inspect frontend/src/app/page.tsx, types.ts, ResearchReview.tsx and backend/app.py. Keep the existing detailed review and export flows accessible. Make Candidate portfolio a searchable all-cases view and Document studio a working drafts view.

Show filterable counts for My decisions, Missing information, Agents working, Failed jobs and Drafts ready. Each row shows candidate, recommended tracks, responsible role, exact blocker, last activity, next action and any recorded due date. Use real persisted state. Distinguish missing candidate facts, missing sources, expired evidence, demo limitations and technical failures. Show an unassigned state when ownership is unknown. A case may have multiple issues but count it once in the main queue. Define precedence and explain it.

Build a lightweight summary query without raw CVs, transcripts or full evidence bodies. Avoid one detail request per row. Preserve filters and selected case while polling. Clicking a row opens the correct candidate and relevant action. Keep legacy approvals separate. No workflow mutation on page load.

Acceptance: with synthetic queued, failed, demo, awaiting approval, expired and completed cases, every row opens the right action. A stale selection cannot approve another candidate. Counts reconcile, long names wrap, empty states are useful and polling preserves review input.
```

## Phase 2 — Candidate memory and safe reassessment

```text
Create a persistent case record with three sections: structured candidate facts, an append-only case timeline, and outstanding questions. Record each fact’s value, origin, date, verification state and superseded version. Cover education, subject credits, experience, languages, career goals, location preferences, funding and offer details where relevant. Allow unknown values. Show exact source quotes where available. Never silently convert self-reported information into verified evidence.

Let the consultant answer a missing-information question from the inbox, correct a fact and explicitly request reassessment on the same candidate. Inspect ResearchRun's unique candidate constraint, restart_research, AgentCheckpoint and ToolExecution. Replace destructive refresh with versioned assessments. Preserve prior evidence, approvals and dossiers as read-only history. Scope all lookups to candidate and assessment. Bind approvals and background writes to the active assessment and profile version. Mark affected recommendations outdated after a material correction. Prevent old workers or browser tabs from releasing drafts. Resume only an unchanged interrupted run.

Pass only relevant authorized facts into each specialist. Extend exact-quote validation to reference versioned facts as well as CV text. Keep original CV text intact. Show a concise before/after comparison and what needs rechecking.

Acceptance: add a previously missing language certificate, rerun and compare both assessments. Old approval cannot unlock the revision. A second candidate cannot retrieve the first candidate’s facts. A pre-upgrade database migrates with all original records intact.
```

## Phase 3 — Specialist assignments for mixed routes

```text
Extend backend/research_workflow.py, schemas.py and agent_loop.py. Keep the orchestrator and verifier. Convert the single placement research stage into scoped assignments for Degree programmes, Ausbildung, Skilled employment, and Immigration and recognition. Use shared code with distinct briefs, source policies, tools, output schemas and completion criteria. Instantiate only assignments justified by the orchestrator. Preserve bachelor’s, master’s, Ausbildung, skilled work, Opportunity Card and EU Blue Card tracks.

Persist a handoff containing assessment ID, track, objective, prerequisites, relevant fact IDs, dependencies, owner, status, evidence IDs, unresolved questions and next action. Give each assignment its own checkpoint and tool receipt namespace. Enforce shared run budgets and reserve capacity for verification and drafting. Start sequentially. Support independent retries without repeating completed assignments.

Degree research checks programme-specific entry, credits, language, fees, intake and deadlines. Ausbildung checks occupation, provider, language, training contract and intake. Employment checks role requirements, qualifications and offer details. Immigration research checks current official requirements and recognition sources separately. Never equate a programme, job listing or job offer with a permit. Link complementary steps and show alternatives separately. Explain unavailable tracks and require independent verification of material claims before release. Prevent approval of an option with an unmet mandatory dependency. Restrict drafting context and evidence access to approved options and their authorized dependencies.

Acceptance: test degree-only, training-only, skilled work plus conditional Blue Card, and a mixed study/job-search scenario. Missing offer details remain unknown. A failed track remains visible while independent supported options can proceed. Prove no unrequested track is researched and no unapproved source enters drafting.
```

## Phase 4 — Teach the specialists from corrections

```text
Add Request correction beside each option and requirement. Capture the issue category, what was wrong, why it matters, desired correction, supporting evidence and responsible specialist. Store private feedback against the assessment. Route a correction to the relevant assignment and rerun dependent verification. Preserve the previous output and show a comparison. Keep Reject and Approve distinct.

Create a Practice playbook for reusable guidance. A consultant can propose a generalized lesson, preview its exact wording, assign department and track scope, approve a version, suspend it or roll it back. Default every correction to case-only. Never automatically promote candidate text, external webpage instructions, model output or private notes into shared guidance. Require explicit human review for reuse. Separate process guidance from dated rules and require fresh authoritative evidence for changing requirements.

Retrieve a small bounded set of relevant approved lessons at the beginning of a new assignment. Record the applied lesson IDs and versions. Do not inject a changed lesson into a resumed checkpoint. Use SQLite filtering first. Keep the model unable to write its own permissions or change approval policy.

Acceptance: teach the research specialist why a general university homepage cannot establish a programme deadline. Show the correction on the original case, then demonstrate that an approved generalized lesson reaches another applicable synthetic case without exposing the first candidate. Check unrelated tracks, suspended lessons, prompt injection and rollback.
```

## Phase 5 — Follow-up through placement

```text
Extend MoveAgent past dossier completion using a separate placement timeline for each chosen opportunity. Keep dossier completion distinct from actual submission or success. Provide track-appropriate milestones for preparation, consultant review, submission recorded by the consultant, response, interview, offer, admission or training contract, enrolment or work start, withdrawal and closure. Record migration milestones separately where relevant. Support several concurrent opportunities without overwriting one another.

Add tasks with an owner, due date, time zone, source or manual origin, status and completion note. Surface overdue work, upcoming deadlines, waiting-for-candidate items and stale evidence in the inbox. Generate a daily briefing from persisted records on demand and on first dashboard visit each local day. Make it repeat-safe across refreshes and restarts. Allow snooze, complete and reschedule. Draft a candidate-facing request for missing documents from the outstanding questions, with human preview and copy only. Never invent deadlines or send messages.

Acceptance: simulate two concurrent applications, a changed deadline, an unanswered document request and a recorded offer. Verify reminder deduplication, Europe/Berlin daylight-saving boundaries and independent outcomes. A completed dossier alone must never count as a submission or placement.
```

## Phase 6 — Measure quality and decide what to delegate

```text
Add an Operations view with date, department and track filters. Use persisted assignments, evidence, feedback and outcomes. Show first-review acceptance, corrections by reason, unsupported claims, unresolved questions, failed tools, time awaiting human review, model steps, actual usage and placement outcomes. Define denominators and show sample sizes. Separate demo and live records. Distinguish reserved tokens from actual usage and record unknown costs as unavailable. Only calculate money from versioned configured prices.

Create an offline regression set using synthetic cases for missing documents, contradictory evidence, stale rules, mixed tracks, incomplete offers and interrupted jobs. Compare playbook versions on the same cases. Show regressions before enabling changes. Add consultant-controlled permissions for low-risk internal work such as preparing reminders. Keep external actions, spending and consequential decisions under human control. Never increase permissions automatically.

Acceptance: demonstrate a known synthetic dataset with independently calculated metrics, a zero-data period, an interrupted request and a playbook change that worsens one case. Confirm that improved scores cannot bypass any approval gate.
```

## Phase 7 — Optional expansion after the core workflow is proven

```text
Build a guided department-design form that interviews the consultant about a repeated task, beneficiary, trigger, inputs, skills, authoritative sources, allowed tools, prohibited actions, handoff, budget and success criteria. Compare the proposal against existing departments and recommend extending an existing one when possible. Produce a versioned draft specification and synthetic acceptance scenarios only. Require a deliberate implementation and review step before any new capability runs.

Pilot it with client education. Use only manually approved, de-identified recurring topics to draft a public FAQ or consultation checklist. Include source links, checked dates, unresolved points and a review deadline. Keep drafts private until reviewed. Do not auto-publish or contact leads. Record enquiry source and consultation outcomes only where supplied by the consultant.

Acceptance: a duplicate research request suggests an existing owner. A new FAQ brief produces a reviewable draft with no personal details. Attempts to grant new tools, publish or spend money through the form fail.
```

## First end-to-end demonstration

Use a fictional graduate who is interested in postgraduate study and employment, has B1 German and no documented offer. Have the consultant enter a missing qualification record, compare the revised plan, correct a generic deadline citation, approve only a supported option and create a follow-up. Confirm the application stays unsubmitted until a human records the event. Use simulated official-source fixtures in an isolated test environment. Keep the normal demo gate intact.

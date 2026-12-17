# MoveAgent

Single-user Next.js 14 dashboard, FastAPI service, SQLAlchemy/SQLite persistence, and direct GPT-4o tool calling. Route-aware orchestration connects degree study, Ausbildung, skilled work, Opportunity Card and EU Blue Card research, including conditional combinations. Evidence review and human approval unlock route-specific PDF/editable Word dossiers.

## Run locally (PowerShell)

Prerequisites: Node.js 20+ and Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:3000. The database is created automatically at `backend/premium_consultancy.db`. Start the backend from the repository root. Keep a single backend worker so restart recovery does not interfere with another worker. For a frontend production build, use `npm run build` then `npm start`.

## Execution modes

Default `AGENT_MODE=demo` builds a labelled local intake illustration from literal CV/fact cues without credentials. New assessments show zero/unassessed scores, propose statements for director review and research only the indicated interests. They stop at needs_review because no live evidence has been gathered. Existing legacy candidates retain the previous ten-choice demonstration workflow.

To enable live specialists, set `AGENT_MODE=live` and `OPENAI_API_KEY` in `backend/.env`, then restart the backend. Add `BRAVE_SEARCH_API_KEY` for search. For browser rendering, set `RESEARCH_BROWSER_CHANNEL=chrome` for installed Chrome or run `.venv/Scripts/python.exe -m playwright install chromium` for bundled Chromium. Profile text is sent to OpenAI in live mode. GPT-4o uses a bounded, persisted tool loop. Missing credentials fail visibly; live mode never silently falls back to fabricated results. See [agent research](docs/agent-research.md) for capabilities, budgets and source policies.

Phase 4A routes model calls through a compatibility gateway without changing the
default model or demo mode. Resuming an old, unpinned transcript requires explicit
operator confirmation of its original endpoint and account context; changed routes
pause rather than replaying to a different provider. See the
[Phase 4A gateway handoff](docs/phase-4a-model-gateway.md) before upgrading,
resuming old work or using the compatibility rollback switch.

## Workflow

1. Start in the case inbox. Filter My decisions, Missing information, Agents working, Failed jobs or Drafts ready; search all case summaries without loading every profile body. Candidate portfolio uses the same searchable all-case view, and Document studio lists completed drafts.
2. Add a name, German level and extracted CV/transcript text (or a `.txt` file).
3. Review the Candidate Intelligence intake brief, source references, conflicting statements and proposed facts. Accepting a proposal records a self-reported statement, never a verified document. The Chief selects justified research tracks and explains sequencing; questions go to the director inbox and do not block unrelated routes.
4. Inspect source excerpts, candidate facts and verification results. Select supported options, acknowledge uncertainty and record a review note to release drafting. Unsupported options stay blocked. Retry resumes unchanged failed checkpoints; versioned reassessment preserves historical artifacts and approvals with a separate budget.
5. Review route-specific letters or preparation notes and an enquiry email. Export as watermarked PDF or editable DOCX. Nothing is sent or submitted externally.
6. Run on-demand Anabin, ZAB or migration portal checks. These report reachability and direct you to manual review, not an automatic recognition determination.

The inbox is read-only. Opening the overview does not start research, retry jobs or
approve drafting. Its precedence is failed jobs, blocking missing information, human
decisions, active agents and completed drafts; secondary issue details do not
double-count a case. Legacy ten-choice approval remains in its original component.

## Database migration

Phase 3 adds a **Departments** view beside the existing inbox. The Chief of Staff
persists research assignments, evidence handoffs to QA and director decision
requests. Candidate Intelligence, University Placement (the existing mixed-route
specialist adapter) and QA are operational; the other six roles are planned. Pause/resume, bounded retries
and handoff inspection do not bypass approvals. See the [Phase 3 handoff](docs/phase-3-coordination.md)
for contracts, recovery, isolated demonstrations, rollback and limitations.

Phase 4 adds the sourced intake brief, director-reviewed fact proposals and explicit
route dependencies on the same case record. A certificate revision invalidates its
dependent routes; safe independent research can be retained in the next assessment
with original source dates, fresh QA and a new director decision. Existing approval
envelopes still become outdated after a material fact change. See the
[Phase 4 handoff](docs/phase-4-candidate-intelligence.md).

On startup, `backend/migrations.py` idempotently applies:

1. `upgrade_case_inbox`: adds nullable `responsible_role` and `due_at` columns to `candidates`.
2. `upgrade_candidate_memory`: adds `profile_version` and `active_run_id` to `candidates`, `run_id` to `generated_dossiers`, removes the single-run `UNIQUE(candidate_id)` constraint on `research_runs` (adding version/outdated/superseding columns while preserving all existing rows and IDs), and creates `candidate_facts`, `case_timeline` and `case_questions`.
3. `upgrade_department_coordination`: adds `department_assignments`, `assignment_events` and `dispatch_control`. No existing record or approval is rewritten and no historical assessment is automatically dispatched.
4. `upgrade_candidate_intelligence`: adds `intake_briefs`, `fact_proposals` and `intake_routes`. No historical fact, case, assessment or approval is rewritten or automatically dispatched. Follow the Phase 4 handoff for its private-backup and rollback procedure before rolling earlier phases back.
5. `upgrade_model_gateway`: adds `model_route_pins`, preserving existing checkpoints and records. See the Phase 4A handoff for old-checkpoint binding and rollback.

Existing records are preserved intact. Back up `backend/premium_consultancy.db` before changing application versions.

To roll Phase 2 back, stop FastAPI, revert the Phase 2 code, and run:

```powershell
.\.venv\Scripts\python.exe -c "from backend.database import engine; from backend.migrations import downgrade_candidate_memory; downgrade_candidate_memory(engine)"
```

To roll Phase 1 back as well:

```powershell
.\.venv\Scripts\python.exe -c "from backend.database import engine; from backend.migrations import downgrade_case_inbox; downgrade_case_inbox(engine)"
```

Do not run downgrades while the updated ORM is serving requests.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
cd frontend
npm run typecheck
npm run build
```

Tests cover approval enforcement, cross-candidate isolation, rejection/retry, restart recovery, missing live credentials, validation and both export formats. `/docs` and `/openapi.json` expose the API contract. See `docs/api-contract.md` for state and endpoint behaviour.

### Standalone backend checks

- `python backend/test_pdf.py` (or `python -m backend.test_pdf`) uses WeasyPrint's structured HTML path to check three pages, forced section breaks, repeating diagonal watermarks, page bounds and `Page X of Y` counters. On success it writes `backend/test_premium_output.pdf`, regardless of the working directory. Inspect the PDF visually for font appearance and watermark legibility; structural assertions do not replace visual review. Native WeasyPrint libraries, including Pango/GObject, must be available on Windows. Missing libraries produce an error and a nonzero exit code, not a fallback test PDF.
- `python backend/seed_data.py` (or `python -m backend.seed_data`) creates tables in the configured SQLite database and transactionally inserts two illustrative demo profiles and their scores. Repeat runs preserve existing fixtures and unrelated candidates. No admissions, shortage-list eligibility, Anabin recognition, salary thresholds or visa outcomes are asserted as verified. No university matches or approved dossiers are inserted; reject and retry a seeded profile to run the normal matching workflow.

## Scope and deployment limits

- Parts 1–3 of the supplied specification are implemented as a local, single-user application. Bind both services to loopback. Authentication, TLS, distributed jobs and public deployment are not included; add those before exposing candidate information remotely.
- The malformed JSX and legacy OpenAI SDK calls in the supplied snippets are replaced with working components and current SDK syntax. Dependency ranges support current Python rather than the older supplied pins; the frontend lockfile records resolved versions.
- ReportLab remains the portable renderer for plain-text application exports. The explicit structured HTML test path uses WeasyPrint with an allowlist of text tags and page-break styles; external resources and other attributes are disallowed. DOCX export fixes the missing RGBColor import. Plain-text PDF content is escaped.
- CV/PDF OCR is not provided: paste extracted text or load a text file. The interface does not advertise an unsupported PDF dropzone.
- University recommendations, programme names, fees and legal eligibility are not verified by a portal homepage response. No hardcoded regulatory news or invented live alerts are shown. The Anabin portal requires human institution-specific verification.
- PDF uses standard built-in fonts; editable DOCX retains Unicode text. Add licensed Unicode fonts to the PDF engine for full multilingual glyph coverage.
- The application stores personal data in local SQLite without encryption. Protect and back up the database appropriately. API errors avoid exposing upstream secrets.

OpenAI function-calling reference: https://developers.openai.com/api/docs/guides/function-calling

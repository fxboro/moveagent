# Route-aware agent research

New candidate intake uses a durable tool loop and verification before human approval. GPT-4o is called through the local model gateway and OpenAI adapter; direct function calling remains in use, without an external agent framework.

## Specialists and handoffs

1. **Orchestrator** reads the profile and proposes primary, complementary or alternative tracks: master's, bachelor's, Ausbildung, skilled employment, Opportunity Card and EU Blue Card. Its plan includes sequencing/combination rationale, prerequisites to investigate and missing profile facts. Education and immigration routes remain distinct.
2. **Academic and placement specialist** receives that exact plan. It researches concrete programmes for degree tracks, training opportunities for Ausbildung, and relevant employment/official migration requirements for work and card tracks. It must cover every recommended track with options or explicitly mark it unavailable. Up to ten options across the entire plan; there is no ten-university requirement.
3. **Evidence verifier** independently checks every requirement against retrieved excerpts. Mechanical checks enforce candidate/run ownership, exact CV quotes, source allowlisting, document hashes and 24-hour source freshness. Unsupported/contradictory claims block their option. Missing candidate facts remain unknown, and the human must review completeness and unresolved questions.
4. **Dossier specialist** runs only after human approval and uses only selected options. Letters are adapted to the chosen tracks; where a letter is inappropriate it writes a preparation note. Nothing is submitted or sent.

## Available tools

| Tool | Capability |
|---|---|
| search_web | Brave search using generic research terms; allowlisted results only |
| fetch_page | Read official HTML/text/PDF and discover links |
| browse_page | Render JavaScript pages using an isolated Playwright Chromium session |
| extract_document | Extract text from official PDFs, limited to 5 MB / 40 pages; no OCR |
| save_evidence | Store exact excerpts with URL, retrieval time and content hash |
| read_evidence | Retrieve evidence belonging to this research run |
| compare_requirements | Return cited requirements beside exact supplied CV quotes |
| request_human_review | Record unresolved questions for the review screen |

Tools cannot approve, submit, send messages, pay, or mutate external records. Sources are untrusted data. The browser has no inherited user session, service workers or downloads; network requests are intercepted and retrieved through the same HTTPS/domain/public-IP policy. Redirects are individually checked, and validated IP addresses are pinned while TLS checks the official hostname. Non-GET browser requests and websockets are blocked. Allowlist restrictions can prevent third-party assets from rendering; the agent must report that limitation.

## Setup

Install `backend/requirements.txt` in the project virtual environment. In `backend/.env`, set `AGENT_MODE=live` and `OPENAI_API_KEY`. For search, add `BRAVE_SEARCH_API_KEY`; without it, agents can navigate known official sources but search reports unavailable. Set `RESEARCH_BROWSER_CHANNEL=chrome` to use installed Chrome, or leave empty and install Chromium using `.venv/Scripts/python.exe -m playwright install chromium`.

`RESEARCH_ALLOWED_DOMAINS` adds operator-approved official domains, comma-separated. The model cannot extend this list. Avoid generic hosting domains. Candidate profiles go to OpenAI in live mode; do not put candidate identifiers in search queries. The application rejects obvious names, emails and long identifiers in searches, but this is not a comprehensive DLP system.

Default `AGENT_MODE=demo` does not use external APIs or invent verified evidence. Its illustrative combination stops at needs_review. After configuring live mode, use **Start fresh research**. Existing legacy candidates retain their previous workflow.

## Persistence and bounds

SQLite stores stage transcripts, completed results, tool receipts, source snapshots and evidence. A failed stage resumes its transcript; tool receipts prevent replay after a completed tool call. A crash before a receipt is committed may repeat a read-only fetch; evidence storage deduplicates identical records. One Uvicorn worker is required. On server restart, interrupted candidates become failed and can resume explicitly.

Model-stage checkpoints also pin the compatibility provider, model, protocol,
policy version, endpoint/account fingerprint and trusted operation/assignment
context. Unpinned old checkpoints need explicit operator confirmation before
binding; changed or blocked routes cannot resume automatically. The compatibility
switch and its limitations are documented in the
[Phase 4A handoff](phase-4a-model-gateway.md).

Each assessment has 36 model steps, a 100,000-token budget and 600 active seconds shared across stages including drafting. UTF-8 prompt size conservatively reserves tokens before requests; actual usage replaces the reservation when available. Failed model requests retain their reservation. Time is checked between steps, so an in-flight call may overrun the time budget. Network reads and browser navigation also have individual timeouts; PDF processing is limited by bytes/pages rather than a hard memory sandbox. This is a local single-user application, not a multi-tenant production service.

Retry preserves budgets. Fresh research explicitly replaces research artifacts and renews the budget; the audit event is retained. It does not update the candidate profile—create a new assessment when new facts arrive.

Human approval authorizes drafting, not an eligibility decision. A recently retrieved page may itself contain outdated information. Source completeness, applicable rules, programme scope, qualification recognition and candidate documents still require human review. Live provider/model quality and access depend on credentials, quotas and source availability.

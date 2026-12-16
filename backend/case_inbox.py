import json
from collections import Counter, defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    AuditEvent,
    Candidate,
    CaseQuestion,
    Evidence,
    ResearchRun,
    SourceDocument,
)


ACTIVE_STATUSES = {
    'queued', 'triage', 'matching', 'approved',
    'drafting', 'researching', 'verifying',
}
QUEUE_ORDER = (
    'failed_jobs',
    'missing_information',
    'my_decisions',
    'agents_working',
    'drafts_ready',
)


def _json(value, fallback):
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


def _parse_time(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError):
        return None


def _research_state(run):
    plan = _json(run.plan, {}) if run else {}
    proposal = _json(run.proposals, {}) if run else {}
    verification = _json(run.verification, {}) if run else {}
    tracks = [
        recommendation.get('track')
        for recommendation in plan.get('recommendations', [])
        if recommendation.get('track')
    ]
    return plan, proposal, verification, tracks


def _issue(code, detail):
    return {'code': code, 'detail': detail}


def _research_issues(
    candidate,
    plan,
    proposal,
    verification,
    evidence_dates,
):
    issues = []
    missing_facts = plan.get('missing_profile_information') or []
    if missing_facts:
        issues.extend(
            _issue('missing_candidate_fact', str(fact))
            for fact in missing_facts
        )
    for option in proposal.get('options') or []:
        for requirement in option.get('requirements') or []:
            if requirement.get('assessment') == 'unknown' or not requirement.get('candidate_fact'):
                issues.append(_issue(
                    'missing_candidate_fact',
                    f"{option.get('title', 'Option')}: {requirement.get('claim', 'candidate fact is unavailable')}",
                ))
    unavailable = proposal.get('unavailable_tracks') or []
    if unavailable:
        issues.append(_issue(
            'missing_source',
            'No source-backed option is available for: ' + ', '.join(unavailable) + '.',
        ))
    for option_id, option_issues in (verification.get('issues') or {}).items():
        for detail in option_issues:
            if 'fresh' in detail.lower() or 'older than 24 hours' in detail.lower():
                issues.append(_issue('expired_evidence', f'{option_id}: {detail}'))
            elif any(token in detail.lower() for token in ('evidence', 'source', 'requirement')):
                issues.append(_issue('missing_source', f'{option_id}: {detail}'))
    now = datetime.now(timezone.utc)
    expired = [
        retrieved
        for retrieved in evidence_dates
        if (parsed := _parse_time(retrieved)) is not None
        and (now - parsed).total_seconds() > 86400
    ]
    if expired:
        oldest = min(expired, key=lambda value: _parse_time(value) or now)
        issues.append(_issue(
            'expired_evidence',
            f'Source evidence must be refreshed; the oldest relevant retrieval is {oldest}.',
        ))
    if candidate.mode == 'demo':
        limitations = [
            *(proposal.get('limitations') or []),
            *(verification.get('limitations') or []),
        ]
        if limitations:
            issues.append(_issue('demo_limitation', ' '.join(dict.fromkeys(limitations))))
        else:
            issues.append(_issue(
                'demo_limitation',
                'Demo output is illustrative and cannot authorize live actions or drafting.',
            ))
    return list({(item['code'], item['detail']): item for item in issues}.values())


def _role(candidate, workflow, latest_agent):
    if candidate.responsible_role:
        return candidate.responsible_role
    if candidate.current_status in ('awaiting_approval', 'needs_review', 'completed', 'rejected'):
        return 'Human reviewer'
    if candidate.current_status == 'failed':
        return 'Technical operator'
    if candidate.current_status in ('drafting', 'approved'):
        return 'Dossier specialist'
    if candidate.current_status in ('researching', 'verifying'):
        return 'Evidence agents'
    if candidate.current_status in ('queued', 'triage', 'matching'):
        return 'Orchestrator' if workflow == 'research' else 'Concierge'
    return latest_agent


def build_case_inbox(db: Session):
    candidates = list(db.scalars(select(Candidate).order_by(Candidate.id.desc())))
    candidate_ids = [candidate.id for candidate in candidates]
    runs_by_candidate = defaultdict(list)
    if candidate_ids:
        for run in db.scalars(
            select(ResearchRun)
            .where(ResearchRun.candidate_id.in_(candidate_ids))
            .order_by(ResearchRun.version.desc(), ResearchRun.id.desc())
        ):
            runs_by_candidate[run.candidate_id].append(run)
    runs = {}
    for candidate in candidates:
        cand_runs = runs_by_candidate.get(candidate.id, [])
        if candidate.active_run_id:
            match = next((r for r in cand_runs if r.id == candidate.active_run_id), None)
            if match:
                runs[candidate.id] = match
                continue
        if cand_runs:
            runs[candidate.id] = cand_runs[0]

    latest_agents = {}
    latest_events = {}
    if candidate_ids:
        for event in db.scalars(
            select(AuditEvent)
            .where(AuditEvent.candidate_id.in_(candidate_ids))
            .order_by(AuditEvent.id.desc())
        ):
            if event.candidate_id not in latest_agents:
                latest_agents[event.candidate_id] = event.agent
                latest_events[event.candidate_id] = event.created_at

    open_questions_map = defaultdict(list)
    if candidate_ids:
        for question in db.scalars(
            select(CaseQuestion)
            .where(
                CaseQuestion.candidate_id.in_(candidate_ids),
                CaseQuestion.status == 'open',
            )
            .order_by(CaseQuestion.id.desc())
        ):
            if len(open_questions_map[question.candidate_id]) < 5:
                open_questions_map[question.candidate_id].append({
                    'id': question.id,
                    'category': question.category,
                    'question': question.question,
                })

    active_run_ids = [run.id for run in runs.values()]
    evidence_dates = defaultdict(list)
    if active_run_ids:
        evidence_rows = db.execute(
            select(ResearchRun.candidate_id, SourceDocument.retrieved_at)
            .join(SourceDocument, SourceDocument.run_id == ResearchRun.id)
            .join(Evidence, Evidence.document_id == SourceDocument.id)
            .where(Evidence.run_id == ResearchRun.id)
            .where(ResearchRun.id.in_(active_run_ids))
            .distinct()
        ).all()
        for candidate_id, retrieved_at in evidence_rows:
            evidence_dates[candidate_id].append(retrieved_at)

    cases = []
    for candidate in candidates:
        run = runs.get(candidate.id)
        workflow = 'research' if run else 'legacy'
        plan, proposal, verification, tracks = _research_state(run)
        issues = _research_issues(
            candidate, plan, proposal, verification, evidence_dates[candidate.id]
        ) if run else []
        is_outdated = bool(
            run and (run.is_outdated or run.profile_version != (candidate.profile_version or 1))
        )
        if is_outdated:
            issues.insert(0, _issue(
                'missing_candidate_fact',
                run.outdated_reason or 'Recommendations are outdated after a material fact update. Request reassessment.',
            ))
        status = candidate.current_status

        if status == 'failed':
            issues.insert(0, _issue(
                'technical_failure',
                candidate.error or 'The workflow failed before recording a technical reason.',
            ))
            queue = 'failed_jobs'
            action = 'refresh_research' if (workflow == 'research' and is_outdated) else 'retry'
            next_action = (
                'Profile changed after failure; request a new reassessment instead of resuming.'
                if (workflow == 'research' and is_outdated)
                else 'Retry the persisted job and keep its existing budget.'
            )
            blocker = candidate.error or 'Technical failure; no retry reason was recorded.'
        elif status == 'completed' and not is_outdated:
            queue = 'drafts_ready'
            action = 'open_drafts'
            next_action = 'Review editable drafts and export the approved dossier.'
            blocker = 'No active blocker. Drafts are ready for final human review.'
        elif status in ACTIVE_STATUSES:
            queue = 'agents_working'
            action = 'monitor'
            next_action = 'Monitor specialist progress; no action is currently required.'
            blocker = {
                'queued': 'The job is queued for agent processing.',
                'approved': 'Human approval is recorded; drafting has not finished.',
                'drafting': 'The dossier specialist is still preparing drafts.',
            }.get(status, f'Specialists are working in the {status.replace("_", " ")} stage.')
        else:
            eligible = verification.get('eligible_option_ids') or []
            blocking_issues = sorted(
                (
                    item for item in issues
                    if item['code'] in {
                        'expired_evidence', 'missing_source',
                        'demo_limitation', 'missing_candidate_fact',
                    }
                ),
                key=lambda item: (
                    0 if item['code'] == 'expired_evidence'
                    else 1 if item['code'] == 'demo_limitation'
                    else 2 if item['code'] == 'missing_source'
                    else 3
                ),
            )
            stale_evidence = any(
                item['code'] == 'expired_evidence' for item in blocking_issues
            )
            decision_ready = (
                status == 'awaiting_approval'
                and (workflow == 'legacy' or bool(eligible))
                and not stale_evidence
                and not is_outdated
            )
            if decision_ready:
                queue = 'my_decisions'
                action = 'review_research' if workflow == 'research' else 'review_legacy'
                next_action = (
                    'Review source-supported options and record an approval note.'
                    if workflow == 'research'
                    else 'Review the separate legacy ten-choice approval batch.'
                )
                blocker = (
                    f'{len(eligible)} source-supported research '
                    f'{"option awaits" if len(eligible) == 1 else "options await"} human approval.'
                    if workflow == 'research'
                    else 'All ten legacy university choices await a single human approval.'
                )
            elif is_outdated:
                queue = 'missing_information'
                action = 'refresh_research'
                next_action = 'Review updated candidate facts and explicitly request reassessment.'
                blocker = run.outdated_reason or 'Recommendations are outdated after a material fact update.'
            elif status in ('needs_review', 'rejected', 'awaiting_approval'):
                queue = 'missing_information'
                action = 'refresh_research' if workflow == 'research' else 'retry'
                next_action = (
                    'Review limitations, answer open questions, then request reassessment.'
                    if workflow == 'research'
                    else 'Review and retry the legacy ten-choice batch.'
                )
                blocker = blocking_issues[0]['detail'] if blocking_issues else (
                    'The human reviewer rejected this batch; start a fresh decision.'
                    if status == 'rejected'
                    else 'Research ended without a source-supported option for approval.'
                )
            else:
                queue = 'missing_information'
                action = 'refresh_research' if workflow == 'research' else 'retry'
                next_action = 'Review the case state before starting another assessment.'
                blocker = f'No actionable next step is defined for status "{status}".'

        last_activity = max(
            value for value in (
                candidate.created_at,
                latest_events.get(candidate.id),
                run.created_at if run else None,
            ) if value
        )
        cases.append({
            'id': candidate.id,
            'name': candidate.name,
            'workflow': workflow,
            'mode': candidate.mode,
            'status': status,
            'queue': queue,
            'recommended_tracks': tracks or (
                ['Legacy university research'] if workflow == 'legacy' else []
            ),
            'responsible_role': _role(candidate, workflow, latest_agents.get(candidate.id)),
            'blocker': blocker,
            'issues': issues,
            'last_activity': last_activity,
            'next_action': next_action,
            'action': action,
            'due_at': candidate.due_at,
            'profile_version': candidate.profile_version or 1,
            'active_assessment_id': run.id if run else None,
            'assessment_version': run.version if run else None,
            'is_outdated': is_outdated,
            'open_questions': open_questions_map.get(candidate.id, []),
        })

    counts = Counter(case['queue'] for case in cases)
    return cases, {queue: counts[queue] for queue in QUEUE_ORDER}

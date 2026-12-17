"""Candidate memory: versioned facts, append-only timeline, questions and assessment comparison."""
import json
from sqlalchemy import select
from .models import (
    AuditEvent,
    Candidate,
    CandidateFact,
    CaseQuestion,
    CaseTimelineEvent,
    ResearchRun,
    now,
)

ALL_CATEGORIES = (
    'education',
    'subject_credits',
    'experience',
    'languages',
    'career_goals',
    'location_preferences',
    'funding',
    'offer_details',
)

TRACK_CATEGORIES = {
    'masters': ('education', 'subject_credits', 'languages', 'funding', 'location_preferences', 'career_goals'),
    'bachelors': ('education', 'subject_credits', 'languages', 'funding', 'location_preferences', 'career_goals'),
    'ausbildung': ('education', 'languages', 'experience', 'location_preferences', 'career_goals', 'offer_details'),
    'skilled_work': ('education', 'experience', 'languages', 'offer_details', 'location_preferences', 'career_goals'),
    'opportunity_card': ('education', 'experience', 'languages', 'funding', 'location_preferences', 'career_goals'),
    'blue_card': ('education', 'experience', 'languages', 'offer_details', 'location_preferences', 'career_goals'),
}

VERIFY_CATEGORIES = ('education', 'subject_credits', 'experience', 'languages', 'funding', 'offer_details')


def infer_category(text: str) -> str:
    lower = (text or '').lower()
    if any(k in lower for k in ('language', 'german', 'goethe', 'testdaf', 'telc', 'ielts', 'toefl', 'b1', 'b2', 'c1')):
        return 'languages'
    if any(k in lower for k in ('credit', 'ects', 'module', 'transcript', 'gpa', 'grade')):
        return 'subject_credits'
    if any(k in lower for k in ('fund', 'blocked account', 'sperrkonto', 'finance', 'tuition', 'scholarship')):
        return 'funding'
    if any(k in lower for k in ('offer', 'salary', 'contract', 'employer', 'job offer')):
        return 'offer_details'
    if any(k in lower for k in ('experience', 'employment', 'work history', 'years of')):
        return 'experience'
    if any(k in lower for k in ('city', 'location', 'region', 'state', 'relocat')):
        return 'location_preferences'
    if any(k in lower for k in ('goal', 'career', 'preferred', 'motivation')):
        return 'career_goals'
    return 'education'


def append_timeline(
    db,
    candidate_id: int,
    event_type: str,
    actor: str,
    summary: str,
    assessment_id: int | None = None,
    profile_version: int | None = None,
    details: dict | None = None,
):
    if profile_version is None:
        candidate = db.get(Candidate, candidate_id)
        profile_version = candidate.profile_version if candidate else 1
    event = CaseTimelineEvent(
        candidate_id=candidate_id,
        assessment_id=assessment_id,
        profile_version=profile_version,
        event_type=event_type,
        actor=actor,
        summary=summary,
        details=json.dumps(details) if details is not None else None,
        created_at=now(),
    )
    db.add(event)
    return event


def seed_intake_memory(db, candidate: Candidate, assessment_id: int | None = None):
    has_level = candidate.language_level and candidate.language_level != 'None'
    fact = CandidateFact(
        candidate_id=candidate.id,
        category='languages',
        label='German language level (intake)',
        value=f'German {candidate.language_level}' if has_level else None,
        origin='cv_intake',
        recorded_date=candidate.created_at or now(),
        verification_state='self_reported' if has_level else 'unknown',
        source_quote=None,
        version=1,
        profile_version=candidate.profile_version,
        created_at=now(),
    )
    db.add(fact)
    append_timeline(
        db,
        candidate.id,
        'intake_recorded',
        'Intake',
        f'Initial profile recorded (profile v{candidate.profile_version}). Original CV text preserved intact.',
        assessment_id=assessment_id,
        profile_version=candidate.profile_version,
    )


def mark_active_run_outdated(db, candidate: Candidate, reason: str):
    if not candidate.active_run_id:
        return None
    run = db.get(ResearchRun, candidate.active_run_id)
    if not run or run.candidate_id != candidate.id:
        return None
    if run.profile_version < candidate.profile_version and not run.superseded_by_run_id:
        run.is_outdated = True
        run.outdated_reason = reason
        from .models import DepartmentAssignment
        coordinated = db.scalar(select(DepartmentAssignment.id).where(DepartmentAssignment.assessment_id == run.id))
        if coordinated and candidate.current_status in ('queued', 'researching', 'verifying'):
            candidate.current_status = run.status = 'needs_review'
        append_timeline(
            db,
            candidate.id,
            'assessment_outdated',
            'System',
            f'Assessment v{run.version} marked outdated: {reason}',
            assessment_id=run.id,
            profile_version=candidate.profile_version,
        )
    return run


def add_candidate_fact(
    db,
    candidate: Candidate,
    *,
    category: str,
    label: str,
    value: str | None,
    origin: str,
    recorded_date: str | None,
    verification_state: str,
    source_quote: str | None,
    actor: str = 'Consultant',
):
    candidate.profile_version = (candidate.profile_version or 1) + 1
    fact = CandidateFact(
        candidate_id=candidate.id,
        category=category,
        label=label,
        value=value,
        origin=origin,
        recorded_date=recorded_date or now(),
        verification_state=verification_state,
        source_quote=source_quote,
        version=1,
        profile_version=candidate.profile_version,
        created_at=now(),
    )
    db.add(fact)
    db.flush()
    append_timeline(
        db,
        candidate.id,
        'fact_added',
        actor,
        f'Added {category.replace("_", " ")} fact "{label}" ({verification_state.replace("_", " ")}).',
        assessment_id=candidate.active_run_id,
        profile_version=candidate.profile_version,
        details={'fact_id': fact.id, 'category': category, 'verification_state': verification_state},
    )
    mark_active_run_outdated(
        db,
        candidate,
        f'Material fact added ({category.replace("_", " ")}: {label}). Request reassessment to refresh recommendations.',
    )
    from .intelligence import invalidate_routes
    invalidate_routes(db, candidate, fact)
    return fact


def correct_candidate_fact(
    db,
    candidate: Candidate,
    fact_id: int,
    *,
    category: str,
    label: str,
    value: str | None,
    origin: str,
    recorded_date: str | None,
    verification_state: str,
    source_quote: str | None,
    actor: str = 'Consultant',
):
    existing = db.get(CandidateFact, fact_id)
    if not existing or existing.candidate_id != candidate.id:
        raise LookupError('Candidate fact not found for this candidate')
    if existing.superseded_by_id is not None:
        raise ValueError('Fact has already been superseded; correct the current version instead')
    candidate.profile_version = (candidate.profile_version or 1) + 1
    replacement = CandidateFact(
        candidate_id=candidate.id,
        category=category,
        label=label,
        value=value,
        origin=origin,
        recorded_date=recorded_date or now(),
        verification_state=verification_state,
        source_quote=source_quote,
        version=existing.version + 1,
        supersedes_id=existing.id,
        profile_version=candidate.profile_version,
        created_at=now(),
    )
    db.add(replacement)
    db.flush()
    existing.superseded_by_id = replacement.id
    append_timeline(
        db,
        candidate.id,
        'fact_corrected',
        actor,
        f'Corrected {category.replace("_", " ")} fact "{label}" (v{existing.version} -> v{replacement.version}, {verification_state.replace("_", " ")}).',
        assessment_id=candidate.active_run_id,
        profile_version=candidate.profile_version,
        details={
            'previous_fact_id': existing.id,
            'fact_id': replacement.id,
            'category': category,
            'verification_state': verification_state,
        },
    )
    mark_active_run_outdated(
        db,
        candidate,
        f'Material fact corrected ({category.replace("_", " ")}: {label}). Request reassessment to refresh recommendations.',
    )
    from .intelligence import invalidate_routes
    invalidate_routes(db, candidate, replacement, existing)
    return replacement


def sync_assessment_questions(db, candidate_id: int, assessment_id: int, questions: list[str]):
    existing_open = {
        q.question.strip().lower()
        for q in db.scalars(
            select(CaseQuestion).where(
                CaseQuestion.candidate_id == candidate_id,
                CaseQuestion.status == 'open',
            )
        )
    }
    added = []
    for raw in questions:
        text = (raw or '').strip()
        if not text or text.lower() in existing_open:
            continue
        item = CaseQuestion(
            candidate_id=candidate_id,
            assessment_id=assessment_id,
            category=infer_category(text),
            question=text,
            status='open',
            created_at=now(),
        )
        db.add(item)
        existing_open.add(text.lower())
        added.append(item)
    return added


def answer_case_question(
    db,
    candidate: Candidate,
    question_id: int,
    *,
    answer_text: str | None,
    mark_unknown: bool,
    category: str | None,
    label: str | None,
    origin: str,
    recorded_date: str | None,
    verification_state: str,
    source_quote: str | None,
    supersedes_fact_id: int | None,
    actor: str = 'Consultant',
):
    question = db.get(CaseQuestion, question_id)
    if not question or question.candidate_id != candidate.id:
        raise LookupError('Question not found for this candidate')
    if question.status != 'open':
        raise ValueError('Question is already resolved')

    fact_category = category or question.category or infer_category(question.question)
    fact_label = (label or question.question[:120]).strip()
    fact_value = None if mark_unknown else answer_text
    fact_verification = 'unknown' if mark_unknown else verification_state

    if supersedes_fact_id is not None:
        fact = correct_candidate_fact(
            db,
            candidate,
            supersedes_fact_id,
            category=fact_category,
            label=fact_label,
            value=fact_value,
            origin=origin,
            recorded_date=recorded_date,
            verification_state=fact_verification,
            source_quote=source_quote,
            actor=actor,
        )
    else:
        fact = add_candidate_fact(
            db,
            candidate,
            category=fact_category,
            label=fact_label,
            value=fact_value,
            origin=origin,
            recorded_date=recorded_date,
            verification_state=fact_verification,
            source_quote=source_quote,
            actor=actor,
        )
    question.status = 'answered'
    question.answer_text = 'Marked unknown' if mark_unknown else answer_text
    question.linked_fact_id = fact.id
    question.answered_at = now()
    append_timeline(
        db,
        candidate.id,
        'question_answered',
        actor,
        f'Answered outstanding question "{question.question[:120]}".',
        assessment_id=candidate.active_run_id,
        profile_version=candidate.profile_version,
        details={'question_id': question.id, 'fact_id': fact.id, 'verification_state': fact.verification_state},
    )
    return question, fact


def facts_at_profile_version(db, candidate_id: int, profile_version: int | None = None) -> list[CandidateFact]:
    all_facts = list(
        db.scalars(
            select(CandidateFact)
            .where(CandidateFact.candidate_id == candidate_id)
            .order_by(CandidateFact.id)
        )
    )
    from .assignment_scope import CURRENT_ASSIGNMENT
    scope = CURRENT_ASSIGNMENT.get()
    if scope is not None:
        from .models import DepartmentAssignment
        assignment = db.get(DepartmentAssignment, scope[0])
        if candidate_id != assignment.candidate_id or profile_version != assignment.profile_version:
            raise RuntimeError('Candidate facts exceed the assignment case/profile boundary')
        permitted = set(json.loads(assignment.fact_ids))
        all_facts = [fact for fact in all_facts if fact.id in permitted]
    if profile_version is None:
        return [f for f in all_facts if f.superseded_by_id is None]
    by_id = {f.id: f for f in all_facts}
    active = []
    for fact in all_facts:
        if fact.profile_version > profile_version:
            continue
        if fact.superseded_by_id is None:
            active.append(fact)
        else:
            successor = by_id.get(fact.superseded_by_id)
            if successor is None or successor.profile_version > profile_version:
                active.append(fact)
    return active


def authorized_facts_for_stage(
    db,
    candidate_id: int,
    stage: str,
    profile_version: int | None = None,
    tracks: list[str] | None = None,
) -> dict:
    facts = facts_at_profile_version(db, candidate_id, profile_version)
    if stage == 'plan':
        allowed = set(ALL_CATEGORIES)
    elif stage == 'verify':
        allowed = set(VERIFY_CATEGORIES)
    elif tracks:
        allowed = set()
        for track in tracks:
            allowed.update(TRACK_CATEGORIES.get(track, ALL_CATEGORIES))
    else:
        allowed = set(ALL_CATEGORIES)

    scoped = [f for f in facts if f.category in allowed]
    verified, statements, unknowns = [], [], []
    for f in scoped:
        item = {
            'id': f.id,
            'category': f.category,
            'label': f.label,
            'value': f.value,
            'origin': f.origin,
            'recorded_date': f.recorded_date,
            'verification_state': f.verification_state,
            'source_quote': f.source_quote,
            'version': f.version,
        }
        if f.verification_state == 'verified_document':
            verified.append(item)
        elif f.verification_state == 'self_reported':
            statements.append(item)
        else:
            unknowns.append(item)
    return {
        'profile_version': profile_version,
        'verified_documents': verified,
        'candidate_statements': statements,
        'unknowns': unknowns,
    }


def authorized_quote_sources(db, candidate_id: int, profile_version: int | None = None) -> list[dict]:
    sources = []
    for f in facts_at_profile_version(db, candidate_id, profile_version):
        if f.value:
            sources.append({
                'fact_id': f.id,
                'text': f.value,
                'verification_state': f.verification_state,
                'origin': f.origin,
            })
        if f.source_quote:
            sources.append({
                'fact_id': f.id,
                'text': f.source_quote,
                'verification_state': f.verification_state,
                'origin': f.origin,
            })
    return sources


def quote_match_source(quote: str, raw_cv_text: str, fact_sources: list[dict]) -> str | None:
    if not quote:
        return None
    if quote in (raw_cv_text or ''):
        return 'cv_text'
    for item in fact_sources:
        if quote in item['text']:
            return f"fact:{item['fact_id']}:{item['verification_state']}"
    return None


def _fact_dict(fact: CandidateFact) -> dict:
    return {
        'id': fact.id,
        'candidate_id': fact.candidate_id,
        'category': fact.category,
        'label': fact.label,
        'value': fact.value,
        'origin': fact.origin,
        'recorded_date': fact.recorded_date,
        'verification_state': fact.verification_state,
        'source_quote': fact.source_quote,
        'version': fact.version,
        'supersedes_id': fact.supersedes_id,
        'superseded_by_id': fact.superseded_by_id,
        'is_current': fact.superseded_by_id is None,
        'profile_version': fact.profile_version,
        'created_at': fact.created_at,
    }


def _question_dict(question: CaseQuestion) -> dict:
    return {
        'id': question.id,
        'candidate_id': question.candidate_id,
        'assessment_id': question.assessment_id,
        'category': question.category,
        'question': question.question,
        'status': question.status,
        'answer_text': question.answer_text,
        'linked_fact_id': question.linked_fact_id,
        'answered_at': question.answered_at,
        'created_at': question.created_at,
    }


def case_record_detail(db, candidate_id: int) -> dict:
    candidate = db.get(Candidate, candidate_id)
    facts = [
        _fact_dict(f)
        for f in db.scalars(
            select(CandidateFact)
            .where(CandidateFact.candidate_id == candidate_id)
            .order_by(CandidateFact.id.desc())
        )
    ]
    timeline_rows = list(
        db.scalars(
            select(CaseTimelineEvent)
            .where(CaseTimelineEvent.candidate_id == candidate_id)
            .order_by(CaseTimelineEvent.id.desc())
        )
    )
    if timeline_rows:
        timeline = [
            {
                'id': e.id,
                'assessment_id': e.assessment_id,
                'profile_version': e.profile_version,
                'event_type': e.event_type,
                'actor': e.actor,
                'summary': e.summary,
                'details': json.loads(e.details) if e.details else None,
                'created_at': e.created_at,
            }
            for e in timeline_rows
        ]
    else:
        timeline = [
            {
                'id': e.id,
                'assessment_id': candidate.active_run_id if candidate else None,
                'profile_version': candidate.profile_version if candidate else 1,
                'event_type': 'audit_event',
                'actor': e.agent or 'System',
                'summary': e.message or '',
                'details': None,
                'created_at': e.created_at,
            }
            for e in db.scalars(
                select(AuditEvent)
                .where(AuditEvent.candidate_id == candidate_id)
                .order_by(AuditEvent.id.desc())
            )
        ]
    questions = [
        _question_dict(q)
        for q in db.scalars(
            select(CaseQuestion)
            .where(CaseQuestion.candidate_id == candidate_id)
            .order_by(CaseQuestion.status.desc(), CaseQuestion.id.desc())
        )
    ]
    return {
        'candidate_id': candidate_id,
        'profile_version': candidate.profile_version if candidate else 1,
        'active_assessment_id': candidate.active_run_id if candidate else None,
        'facts': facts,
        'timeline': timeline,
        'questions': questions,
    }


def _json_load(raw, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default


def assessment_summaries(db, candidate_id: int) -> list[dict]:
    candidate = db.get(Candidate, candidate_id)
    active_id = candidate.active_run_id if candidate else None
    runs = list(
        db.scalars(
            select(ResearchRun)
            .where(ResearchRun.candidate_id == candidate_id)
            .order_by(ResearchRun.version.desc(), ResearchRun.id.desc())
        )
    )
    items = []
    for run in runs:
        plan = _json_load(run.plan, {})
        proposal = _json_load(run.proposals, {})
        verification = _json_load(run.verification, {})
        items.append({
            'id': run.id,
            'version': run.version,
            'profile_version': run.profile_version,
            'status': run.status,
            'stage': run.stage,
            'mode': run.mode or (candidate.mode if candidate else 'demo'),
            'is_active': run.id == active_id,
            'is_outdated': bool(run.is_outdated),
            'outdated_reason': run.outdated_reason,
            'superseded_by_run_id': run.superseded_by_run_id,
            'approved_ids': _json_load(run.approved_ids, []),
            'approved_profile_version': run.approved_profile_version,
            'tracks': [r.get('track') for r in plan.get('recommendations', []) if r.get('track')],
            'option_count': len(proposal.get('options', [])),
            'eligible_count': len(verification.get('eligible_option_ids', [])),
            'created_at': run.created_at,
        })
    return items


def compare_assessments(
    db,
    candidate_id: int,
    from_run_id: int | None = None,
    to_run_id: int | None = None,
) -> dict | None:
    runs = list(
        db.scalars(
            select(ResearchRun)
            .where(ResearchRun.candidate_id == candidate_id)
            .order_by(ResearchRun.version.asc(), ResearchRun.id.asc())
        )
    )
    by_id = {r.id: r for r in runs}
    if from_run_id is not None and from_run_id not in by_id:
        raise LookupError('Baseline assessment not found for this candidate')
    if to_run_id is not None and to_run_id not in by_id:
        raise LookupError('Target assessment not found for this candidate')
    if len(runs) < 2:
        return None
    to_run = by_id[to_run_id] if to_run_id is not None else runs[-1]
    if from_run_id is not None:
        from_run = by_id[from_run_id]
    else:
        earlier = [r for r in runs if r.id != to_run.id]
        from_run = earlier[-1]

    from_plan = _json_load(from_run.plan, {})
    to_plan = _json_load(to_run.plan, {})
    from_prop = _json_load(from_run.proposals, {})
    to_prop = _json_load(to_run.proposals, {})
    from_ver = _json_load(from_run.verification, {})
    to_ver = _json_load(to_run.verification, {})

    from_tracks = [r.get('track') for r in from_plan.get('recommendations', []) if r.get('track')]
    to_tracks = [r.get('track') for r in to_plan.get('recommendations', []) if r.get('track')]
    from_opts = {o['id']: o.get('title', o['id']) for o in from_prop.get('options', []) if 'id' in o}
    to_opts = {o['id']: o.get('title', o['id']) for o in to_prop.get('options', []) if 'id' in o}
    from_elig = list(from_ver.get('eligible_option_ids', []))
    to_elig = list(to_ver.get('eligible_option_ids', []))

    all_facts = list(
        db.scalars(
            select(CandidateFact)
            .where(CandidateFact.candidate_id == candidate_id)
            .order_by(CandidateFact.id.asc())
        )
    )
    fact_by_id = {f.id: f for f in all_facts}
    facts_changed = []
    for fact in all_facts:
        if from_run.profile_version < fact.profile_version <= to_run.profile_version:
            prev = fact_by_id.get(fact.supersedes_id) if fact.supersedes_id else None
            facts_changed.append({
                'fact_id': fact.id,
                'category': fact.category,
                'label': fact.label,
                'previous_value': prev.value if prev else None,
                'previous_verification_state': prev.verification_state if prev else None,
                'new_value': fact.value,
                'new_verification_state': fact.verification_state,
                'origin': fact.origin,
                'source_quote': fact.source_quote,
                'profile_version': fact.profile_version,
            })

    recheck_items = []
    prev_approved = _json_load(from_run.approved_ids, [])
    if prev_approved:
        recheck_items.append(
            f'Prior assessment v{from_run.version} approved {len(prev_approved)} option(s); '
            'previous approvals never unlock this revision and require fresh human review.'
        )
    for change in facts_changed:
        if change['new_verification_state'] != 'verified_document':
            recheck_items.append(
                f'Fact "{change["label"]}" ({change["category"].replace("_", " ")}) is '
                f'{change["new_verification_state"].replace("_", " ")}; confirm supporting documents before acting.'
            )
    added_elig = [oid for oid in to_elig if oid not in from_elig]
    removed_elig = [oid for oid in from_elig if oid not in to_elig]
    if added_elig:
        recheck_items.append('Newly source-supported options require fresh source & eligibility review: ' + ', '.join(added_elig) + '.')
    if removed_elig:
        recheck_items.append('Previously supported options are no longer eligible: ' + ', '.join(removed_elig) + '.')
    open_qs = list(
        db.scalars(
            select(CaseQuestion).where(
                CaseQuestion.candidate_id == candidate_id,
                CaseQuestion.status == 'open',
            )
        )
    )
    if open_qs:
        recheck_items.append(f'{len(open_qs)} outstanding question(s) remain open in the case record.')
    if not recheck_items:
        recheck_items.append('Verify official source currency and candidate documents before releasing drafts.')

    def _meta(run):
        return {
            'id': run.id,
            'version': run.version,
            'profile_version': run.profile_version,
            'status': run.status,
            'mode': run.mode,
            'is_outdated': bool(run.is_outdated),
            'approved_ids': _json_load(run.approved_ids, []),
            'created_at': run.created_at,
        }

    return {
        'from_assessment': _meta(from_run),
        'to_assessment': _meta(to_run),
        'facts_changed': facts_changed,
        'tracks_added': [t for t in to_tracks if t not in from_tracks],
        'tracks_removed': [t for t in from_tracks if t not in to_tracks],
        'tracks_retained': [t for t in to_tracks if t in from_tracks],
        'options_added': [{'id': oid, 'title': title} for oid, title in to_opts.items() if oid not in from_opts],
        'options_removed': [{'id': oid, 'title': title} for oid, title in from_opts.items() if oid not in to_opts],
        'options_retained': [{'id': oid, 'title': title} for oid, title in to_opts.items() if oid in from_opts],
        'eligible_before': from_elig,
        'eligible_after': to_elig,
        'recheck_items': recheck_items,
    }

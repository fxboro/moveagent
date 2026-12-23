from contextlib import asynccontextmanager
from io import BytesIO
import json
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update, delete
from sqlalchemy.orm import Session
from .database import Base, engine, get_db, SessionLocal
from .models import Candidate, OpportunityScore, UniversityMatch, GeneratedDossier, AuditEvent, RegulatoryCheck, ResearchRun, AgentCheckpoint, ToolExecution, Evidence, SourceDocument, DepartmentAssignment, DispatchControl
from .schemas import (
    Approval,
    CandidateCreate,
    CandidateFactCreate,
    CaseInbox,
    CheckRequest,
    QuestionAnswerRequest,
    ReassessRequest,
    ResearchApproval,
    DispatchRequest,
    AssignmentActionRequest,
    AssignmentView,
    DepartmentDetail,
    DepartmentRegistry,
    DispatchView,
    IntelligenceView,
    ProposalDecision,
    ProposalDecisionView,
    HealthView,
    PolicyEditRequest,
    PolicyRollbackRequest,
    SpendingCeilingRequest,
    DryRunRequest,
)
from .research_workflow import process_research_candidate, draft_research_candidate, get_run, research_detail, eligible_now
from .agents import mode, process_candidate, draft_candidate, log
from .case_inbox import build_case_inbox
from .case_memory import (
    add_candidate_fact,
    answer_case_question,
    append_timeline,
    assessment_summaries,
    case_record_detail,
    compare_assessments,
    correct_candidate_fact,
    seed_intake_memory,
)
from .migrations import (
    upgrade_case_inbox, upgrade_candidate_memory, upgrade_department_coordination,
    upgrade_candidate_intelligence, upgrade_model_gateway, upgrade_routing_spending,
    upgrade_university_programme_gateway,
)
from .model_gateway import MODEL, readiness
from .local_inference import OllamaAdapter, local_status
from .privacy import data_policy, PrivacyBlock
from . import coordination, intelligence
from . import routing
from .scraper import query_anabin_on_demand
from .document_builder import compile_premium_watermarked_pdf, compile_editable_word_doc

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    upgrade_case_inbox(engine)
    upgrade_candidate_memory(engine)
    upgrade_department_coordination(engine)
    upgrade_candidate_intelligence(engine)
    upgrade_model_gateway(engine)
    upgrade_routing_spending(engine)
    upgrade_university_programme_gateway(engine)
    with SessionLocal() as db:
        interrupted = list(db.scalars(select(Candidate).where(Candidate.current_status.in_(['queued', 'triage', 'matching', 'approved', 'drafting', 'researching', 'verifying']))))
        for candidate in interrupted:
            if db.scalar(select(DepartmentAssignment.id).where(DepartmentAssignment.candidate_id == candidate.id)):
                continue
            candidate.current_status = 'failed'
            candidate.error = 'Processing interrupted by server restart. Retry to continue.'
            run = get_run(db, candidate.id)
            if run and run.status in ('queued', 'researching', 'verifying', 'approved', 'drafting'):
                run.status = 'failed'
                run.error = candidate.error
            log(db, candidate.id, 'System', candidate.error)
        db.commit()
    yield

app = FastAPI(title='MoveAgent', version='1.0.0', lifespan=lifespan)

def record(obj):
    return {column.name: getattr(obj, column.name) for column in obj.__table__.columns}

def require_candidate(db, cid):
    candidate = db.get(Candidate, cid)
    if candidate is None:
        raise HTTPException(404, 'Candidate not found')
    return candidate

@app.get('/health', response_model=HealthView)
def health():
    current_mode = mode()
    try:
        policy = data_policy()
    except PrivacyBlock:
        policy = 'cloud_authorized'
        policy_readiness = 'configuration_error'
    else:
        policy_readiness = None
    local = local_status()
    if policy == 'local_only' and current_mode == 'live':
        policy_readiness = 'blocked'
    elif policy == 'hybrid' and current_mode == 'live':
        policy_readiness = readiness(current_mode)
    return {
        'status': 'ok',
        'mode': current_mode,
        'model': MODEL if policy in ('cloud_authorized', 'hybrid') else local['model'],
        'model_readiness': policy_readiness or readiness(current_mode),
        'privacy_policy': policy,
        'local_inference': local,
    }


@app.get('/model-settings')
def model_settings(db: Session = Depends(get_db)):
    return routing.policy_view(db)


@app.post('/model-settings/policies/{policy_id}/edit')
def edit_model_policy(policy_id: int, request: PolicyEditRequest, db: Session = Depends(get_db)):
    try:
        policy = routing.switch_policy(
            db, policy_id, request.enabled, request.reason,
            model=request.model, provider=request.provider, protocol=request.protocol,
            capabilities=request.capabilities, data_permissions=request.data_permissions,
            estimated_price=request.estimated_price,
        )
    except routing.RoutingError as exc:
        raise HTTPException(409, detail={'code': exc.code, 'message': str(exc)})
    return routing.policy_view(db)


@app.post('/model-settings/policies/{policy_id}/rollback')
def rollback_model_policy(policy_id: int, request: PolicyRollbackRequest, db: Session = Depends(get_db)):
    try:
        routing.rollback_policy(db, policy_id, request.history_id)
    except routing.RoutingError as exc:
        raise HTTPException(409, detail={'code': exc.code, 'message': str(exc)})
    return routing.policy_view(db)


@app.post('/model-settings/spending')
def set_spending_ceiling(request: SpendingCeilingRequest):
    if request.daily_usd is not None and request.daily_usd < 0:
        raise HTTPException(422, 'daily_usd must be non-negative')
    if request.monthly_usd is not None and request.monthly_usd < 0:
        raise HTTPException(422, 'monthly_usd must be non-negative')
    return routing.update_ceiling(request.daily_usd, request.monthly_usd, request.hard)


@app.post('/model-settings/dry-run')
def model_settings_dry_run(request: DryRunRequest, db: Session = Depends(get_db)):
    return routing.dry_run(db, request.operation, request.department)

@app.get('/dashboard')
def dashboard(db: Session = Depends(get_db)):
    return {'mode': mode(), 'candidates': [record(c) for c in db.scalars(select(Candidate).order_by(Candidate.id.desc()))],
            'checks': [record(c) for c in db.scalars(select(RegulatoryCheck).order_by(RegulatoryCheck.id.desc()).limit(12))]}

@app.get('/case-inbox', response_model=CaseInbox)
def case_inbox(db: Session = Depends(get_db)):
    cases, counts = build_case_inbox(db)
    checks = [record(c) for c in db.scalars(
        select(RegulatoryCheck).order_by(RegulatoryCheck.id.desc()).limit(12)
    )]
    return {'mode': mode(), 'cases': cases, 'counts': counts, 'checks': checks}


@app.get('/departments', response_model=DepartmentRegistry)
def departments(db: Session = Depends(get_db)):
    return coordination.list_departments(db)


@app.get('/departments/{department_id}', response_model=DepartmentDetail)
def department(department_id: str, db: Session = Depends(get_db)):
    return coordination.department_detail(db, department_id)


@app.post('/dispatch/control', response_model=DispatchView)
def dispatch_control(payload: DispatchRequest, background: BackgroundTasks, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    control = db.get(DispatchControl, 1)
    control.paused = payload.action == 'pause'
    db.commit()
    result = coordination.dispatch_record(db)
    if not control.paused:
        background.add_task(coordination.run_worker)
    return result


@app.post('/candidates/{cid}/assignments', status_code=202, response_model=AssignmentView)
def dispatch_assessment(cid: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    candidate = require_candidate(db, cid)
    run = get_run(db, cid)
    existing = db.scalar(select(DepartmentAssignment).where(
        DepartmentAssignment.assessment_id == (run.id if run else None),
        DepartmentAssignment.department_id.in_(['candidate_intelligence', 'university_placement'])
    ).order_by(DepartmentAssignment.id))
    if not run or (not existing and candidate.current_status != 'queued'):
        raise HTTPException(409, 'Only the current queued research assessment can be dispatched')
    assignment = coordination.enqueue(db, candidate, run, existing.department_id if existing else 'candidate_intelligence')
    db.commit()
    result = coordination.assignment_record(db, assignment)
    background.add_task(coordination.run_worker)
    return result


@app.post('/assignments/{assignment_id}/actions', response_model=AssignmentView)
def control_assignment(assignment_id: int, payload: AssignmentActionRequest, background: BackgroundTasks, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    result = coordination.assignment_action(db, assignment_id, payload.action)
    db.commit()
    if payload.action != 'cancel':
        background.add_task(coordination.run_worker)
    return result


@app.post('/candidates/triage', status_code=202)
def triage_new_candidate(payload: CandidateCreate, background: BackgroundTasks, db: Session = Depends(get_db)):
    if not payload.name.strip() or not payload.raw_cv_text.strip():
        raise HTTPException(422, 'Name and CV text cannot be blank')
    execution_mode = mode()
    candidate = Candidate(**payload.model_dump(exclude={'workflow'}), mode=execution_mode, profile_version=1)
    db.add(candidate)
    db.flush()
    run = None
    if payload.workflow == 'research':
        run = ResearchRun(
            candidate_id=candidate.id,
            version=1,
            profile_version=1,
            status='queued',
            mode=execution_mode,
        )
        db.add(run)
        db.flush()
        candidate.active_run_id = run.id
    seed_intake_memory(db, candidate, assessment_id=run.id if run else None)
    log(db, candidate.id, 'Intake', 'Candidate queued for assessment.')
    if run:
        coordination.enqueue(db, candidate, run, 'candidate_intelligence')
    db.commit()
    if payload.workflow == 'research':
        background.add_task(coordination.run_worker)
    else:
        background.add_task(process_candidate, candidate.id)
    return {'candidate_id': candidate.id, 'status': 'queued', 'assessment_id': run.id if run else None}

@app.get('/candidates/{cid}')
def candidate_detail(cid: int, assessment_id: int | None = None, db: Session = Depends(get_db)):
    candidate = require_candidate(db, cid)
    viewed_run = get_run(db, cid, assessment_id) if assessment_id is not None else get_run(db, cid)
    if assessment_id is not None and viewed_run is None:
        raise HTTPException(404, 'Assessment not found for this candidate')
    score = db.scalar(select(OpportunityScore).where(OpportunityScore.candidate_id == cid))
    if viewed_run is not None:
        dossiers = list(db.scalars(
            select(GeneratedDossier).where(
                GeneratedDossier.candidate_id == cid,
                GeneratedDossier.run_id == viewed_run.id,
            )
        ))
        if not dossiers and viewed_run.version == 1:
            dossiers = list(db.scalars(
                select(GeneratedDossier).where(
                    GeneratedDossier.candidate_id == cid,
                    GeneratedDossier.run_id.is_(None),
                )
            ))
    else:
        dossiers = list(db.scalars(select(GeneratedDossier).where(GeneratedDossier.candidate_id == cid)))
    return {
        **record(candidate),
        'research': research_detail(db, cid, viewed_run.id if viewed_run else None),
        'assessments': assessment_summaries(db, cid),
        'assessment_comparison': compare_assessments(db, cid, to_run_id=viewed_run.id) if viewed_run else None,
        'case_record': case_record_detail(db, cid),
        'intelligence': intelligence.intelligence_detail(db, candidate, viewed_run),
        'triage_matrix': record(score) if score else None,
        'matches': [record(m) for m in db.scalars(select(UniversityMatch).where(UniversityMatch.candidate_id == cid).order_by(UniversityMatch.id))],
        'dossiers': [record(d) for d in dossiers],
        'events': [record(e) for e in db.scalars(select(AuditEvent).where(AuditEvent.candidate_id == cid).order_by(AuditEvent.id))],
    }

@app.get('/candidates/{cid}/case-record')
def get_case_record(cid: int, db: Session = Depends(get_db)):
    require_candidate(db, cid)
    return case_record_detail(db, cid)


@app.get('/candidates/{cid}/intelligence', response_model=IntelligenceView)
def get_intelligence(cid: int, assessment_id: int | None = None, db: Session = Depends(get_db)):
    candidate = require_candidate(db, cid)
    run = get_run(db, cid, assessment_id)
    if assessment_id is not None and run is None:
        raise HTTPException(404, 'Assessment not found for this case')
    return intelligence.intelligence_detail(db, candidate, run)


@app.post('/candidates/{cid}/intelligence/local-extract', status_code=202)
def local_extract_intelligence(cid: int, assessment_id: int | None = None, db: Session = Depends(get_db)):
    candidate = require_candidate(db, cid)
    run = get_run(db, cid, assessment_id)
    if assessment_id is not None and run is None:
        raise HTTPException(404, 'Assessment not found for this case')
    if run is None:
        raise HTTPException(409, 'An active assessment is required for local extraction')
    try:
        policy = data_policy()
    except PrivacyBlock as exc:
        raise HTTPException(503, str(exc)) from exc
    if policy == 'cloud_authorized':
        raise HTTPException(409, 'Local extraction is disabled by cloud-authorized policy')
    try:
        result = OllamaAdapter().extract(candidate.raw_cv_text)
    except Exception as exc:
        code = getattr(exc, 'code', 'provider_error')
        raise HTTPException(503, detail={'code': code, 'message': str(exc), 'recovery': 'Review Ollama setup and retry; no data was sent outside the loopback adapter.'}) from exc
    proposal_ids = []
    tools = intelligence.IntakeTools(run.id)
    for fact in result.facts:
        proposal = tools.propose_fact(
            category=fact.category,
            label=fact.label,
            value=fact.value,
            document_ref='cv',
            source_quote=fact.source_quote,
            supersedes_fact_id=None,
        )
        proposal_ids.append(proposal['proposal_id'])
    db.commit()
    return {
        'assessment_id': run.id,
        'proposal_ids': proposal_ids,
        'facts': [fact.model_dump() for fact in result.facts],
        'coverage': {
            'chunks': result.chunks,
            'processed_chunks': result.processed_chunks,
            'incomplete': result.incomplete,
        },
        'limitations': result.limitations,
        'human_review_required': True,
    }


@app.post('/candidates/{cid}/fact-proposals/{proposal_id}/decision', response_model=ProposalDecisionView)
def decide_fact_proposal(cid: int, proposal_id: int, payload: ProposalDecision, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    result = intelligence.decide_proposal(db, require_candidate(db, cid), proposal_id, payload)
    db.commit()
    return result


@app.post('/candidates/{cid}/facts', status_code=201)
def create_fact(cid: int, payload: CandidateFactCreate, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    candidate = require_candidate(db, cid)
    fact = add_candidate_fact(
        db,
        candidate,
        category=payload.category,
        label=payload.label,
        value=payload.value,
        origin=payload.origin,
        recorded_date=payload.recorded_date,
        verification_state=payload.verification_state,
        source_quote=payload.source_quote,
    )
    db.commit()
    return {'fact_id': fact.id, 'profile_version': candidate.profile_version, 'case_record': case_record_detail(db, cid)}

@app.post('/candidates/{cid}/facts/{fact_id}/correct', status_code=201)
def correct_fact(cid: int, fact_id: int, payload: CandidateFactCreate, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    candidate = require_candidate(db, cid)
    try:
        fact = correct_candidate_fact(
            db,
            candidate,
            fact_id,
            category=payload.category,
            label=payload.label,
            value=payload.value,
            origin=payload.origin,
            recorded_date=payload.recorded_date,
            verification_state=payload.verification_state,
            source_quote=payload.source_quote,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {'fact_id': fact.id, 'profile_version': candidate.profile_version, 'case_record': case_record_detail(db, cid)}

@app.post('/candidates/{cid}/questions/{qid}/answer')
def answer_question(cid: int, qid: int, payload: QuestionAnswerRequest, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    candidate = require_candidate(db, cid)
    try:
        question, fact = answer_case_question(
            db,
            candidate,
            qid,
            answer_text=payload.answer_text,
            mark_unknown=payload.mark_unknown,
            category=payload.category,
            label=payload.label,
            origin=payload.origin,
            recorded_date=payload.recorded_date,
            verification_state=payload.verification_state,
            source_quote=payload.source_quote,
            supersedes_fact_id=payload.supersedes_fact_id,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {
        'question_id': question.id,
        'fact_id': fact.id,
        'profile_version': candidate.profile_version,
        'case_record': case_record_detail(db, cid),
    }

@app.get('/candidates/{cid}/assessments/compare')
def compare_candidate_assessments(
    cid: int,
    from_run_id: int | None = None,
    to_run_id: int | None = None,
    db: Session = Depends(get_db),
):
    require_candidate(db, cid)
    try:
        comparison = compare_assessments(db, cid, from_run_id=from_run_id, to_run_id=to_run_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    if comparison is None:
        raise HTTPException(409, 'At least two assessments are required for comparison')
    return comparison

@app.post('/candidates/{cid}/approve', status_code=202)
def approve(cid: int, payload: Approval, background: BackgroundTasks, db: Session = Depends(get_db)):
    coordination.director_only()
    require_candidate(db, cid)
    if get_run(db, cid):
        raise HTTPException(409, 'Use research approval with verified option IDs')
    matches = list(db.scalars(select(UniversityMatch).where(UniversityMatch.candidate_id == cid)))
    if len(set(payload.approved_ids)) != 10 or set(payload.approved_ids) != {m.id for m in matches}:
        raise HTTPException(422, 'Approve exactly the ten distinct matches belonging to this candidate')
    changed = db.execute(update(Candidate).where(Candidate.id == cid, Candidate.current_status == 'awaiting_approval').values(current_status='approved'))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Candidate is not awaiting approval')
    for match in matches:
        match.is_approved_by_human = True
    log(db, cid, 'Human reviewer', 'All ten university research choices approved for drafting.')
    db.commit()
    background.add_task(draft_candidate, cid)
    return {'status': 'approved'}

@app.post('/candidates/{cid}/research/approve', status_code=202)
def approve_research(cid: int, payload: ResearchApproval, background: BackgroundTasks, db: Session = Depends(get_db)):
    coordination.director_only()
    candidate = require_candidate(db, cid)
    run = get_run(db, cid)
    if not run or candidate.current_status != 'awaiting_approval':
        raise HTTPException(409, 'Candidate is not awaiting research approval')
    coordinated_qa = db.scalar(select(DepartmentAssignment).where(
        DepartmentAssignment.assessment_id == run.id,
        DepartmentAssignment.department_id == 'quality_assurance'))
    if coordinated_qa and coordinated_qa.state != 'waiting_for_review':
        raise HTTPException(409, 'Wait for the persisted QA handoff before recording a decision')
    if payload.assessment_id is not None and payload.assessment_id != run.id:
        raise HTTPException(409, 'Stale assessment selection. Reload the active assessment before approving.')
    if payload.profile_version is not None and payload.profile_version != candidate.profile_version:
        raise HTTPException(409, 'Candidate facts changed since this screen loaded. Review and reassess before approving.')
    if run.is_outdated or run.profile_version != candidate.profile_version:
        raise HTTPException(409, 'Recommendations are outdated after a material fact update. Request reassessment before approving.')
    if not payload.acknowledge_uncertainty or len(payload.review_note.strip()) < 10:
        raise HTTPException(422, 'Acknowledge unresolved eligibility and record your review')
    if len(set(payload.option_ids)) != len(payload.option_ids) or not set(payload.option_ids) <= set(eligible_now(db, run, candidate)):
        raise HTTPException(422, 'Choose distinct source-supported options from this candidate with evidence retrieved within 24 hours')
    changed = db.execute(
        update(Candidate)
        .where(
            Candidate.id == cid,
            Candidate.current_status == 'awaiting_approval',
            Candidate.profile_version == run.profile_version,
        )
        .values(current_status='approved', active_run_id=run.id)
    )
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Approval already processed or profile changed')
    run.approved_ids = json.dumps(payload.option_ids)
    run.review_note = payload.review_note.strip()
    run.approved_profile_version = candidate.profile_version
    run.status = 'approved'
    log(db, cid, 'Human reviewer', f'Assessment v{run.version} approved for drafting: ' + ', '.join(payload.option_ids))
    append_timeline(
        db,
        cid,
        'assessment_approved',
        'Human reviewer',
        f'Approved assessment v{run.version} (profile v{candidate.profile_version}) for drafting: ' + ', '.join(payload.option_ids),
        assessment_id=run.id,
        profile_version=candidate.profile_version,
    )
    qa = db.scalar(select(DepartmentAssignment).where(
        DepartmentAssignment.assessment_id == run.id,
        DepartmentAssignment.department_id == 'quality_assurance',
        DepartmentAssignment.state == 'waiting_for_review'))
    if qa:
        coordination.transition(db, qa, 'completed', 'Director recorded the decision through the existing research approval gate.', actor='Managing director')
        qa.next_action = 'Approved options continue through the existing dossier builder; final decisions remain human.'
    db.commit()
    background.add_task(draft_research_candidate, cid, run.id, candidate.profile_version)
    return {'status': 'approved', 'assessment_id': run.id, 'profile_version': candidate.profile_version}


def _start_versioned_reassessment(cid: int, background: BackgroundTasks, db: Session, reason: str | None = None, expected_profile_version: int | None = None):
    candidate = require_candidate(db, cid)
    prev = get_run(db, cid)
    if not prev or candidate.current_status not in ('failed', 'needs_review', 'rejected', 'awaiting_approval', 'completed'):
        raise HTTPException(409, 'Only stopped or completed research can be reassessed')
    if expected_profile_version is not None and expected_profile_version != candidate.profile_version:
        raise HTTPException(409, 'Candidate facts changed since this screen loaded. Refresh and request reassessment again.')
    changed = db.execute(
        update(Candidate)
        .where(
            Candidate.id == cid,
            Candidate.current_status.in_(['failed', 'needs_review', 'rejected', 'awaiting_approval', 'completed']),
            Candidate.profile_version == candidate.profile_version,
        )
        .values(current_status='queued', error=None)
    )
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Research already running or profile changed')
    execution_mode = mode()
    new_run = ResearchRun(
        candidate_id=cid,
        version=prev.version + 1,
        profile_version=candidate.profile_version,
        status='queued',
        mode=execution_mode,
        stage='plan',
    )
    db.add(new_run)
    db.flush()
    prev.superseded_by_run_id = new_run.id
    candidate.active_run_id = new_run.id
    candidate.mode = execution_mode
    note = f' ({reason.strip()})' if reason and reason.strip() else ''
    log(db, cid, 'Human reviewer', f'Requested versioned reassessment v{new_run.version} on profile v{candidate.profile_version}{note}; prior assessment v{prev.version} preserved as read-only history.')
    append_timeline(
        db,
        cid,
        'reassessment_requested',
        'Human reviewer',
        f'Started assessment v{new_run.version} for profile v{candidate.profile_version}{note}. Prior assessment v{prev.version} preserved read-only.',
        assessment_id=new_run.id,
        profile_version=candidate.profile_version,
        details={'previous_assessment_id': prev.id, 'new_assessment_id': new_run.id},
    )
    coordination.enqueue(db, candidate, new_run, 'candidate_intelligence')
    db.commit()
    background.add_task(coordination.run_worker)
    return {'status': 'queued', 'assessment_id': new_run.id, 'version': new_run.version, 'profile_version': candidate.profile_version}


@app.post('/candidates/{cid}/assessments/reassess', status_code=202)
def reassess_candidate(cid: int, background: BackgroundTasks, payload: ReassessRequest | None = None, db: Session = Depends(get_db)):
    return _start_versioned_reassessment(
        cid,
        background,
        db,
        reason=payload.reason if payload else None,
        expected_profile_version=payload.expected_profile_version if payload else None,
    )


@app.post('/candidates/{cid}/research/restart', status_code=202)
def restart_research(cid: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    return _start_versioned_reassessment(cid, background, db)

@app.post('/candidates/{cid}/reject')
def reject(cid: int, db: Session = Depends(get_db)):
    coordination.director_only()
    candidate = require_candidate(db, cid)
    changed = db.execute(update(Candidate).where(Candidate.id == cid, Candidate.current_status == 'awaiting_approval').values(current_status='rejected'))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Candidate is not awaiting approval')
    run = get_run(db, cid)
    if run:
        run.status = 'rejected'
        qa = db.scalar(select(DepartmentAssignment).where(
            DepartmentAssignment.assessment_id == run.id,
            DepartmentAssignment.department_id == 'quality_assurance',
            DepartmentAssignment.state == 'waiting_for_review'))
        if qa:
            coordination.transition(db, qa, 'completed', 'Director rejected the proposed batch; drafting remains locked.', actor='Managing director')
            qa.next_action = 'Director may request a new versioned assessment.'
        append_timeline(db, cid, 'assessment_rejected', 'Human reviewer', f'Rejected assessment v{run.version}; drafting remains locked.', assessment_id=run.id, profile_version=candidate.profile_version)
    log(db, cid, 'Human reviewer', 'Batch rejected. Drafting remains locked.')
    db.commit()
    return {'status': 'rejected'}

@app.post('/candidates/{cid}/retry', status_code=202)
def retry(cid: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    coordination.director_only()
    coordination.lock(db)
    candidate = require_candidate(db, cid)
    run = get_run(db, cid)
    if run:
        if candidate.current_status != 'failed':
            raise HTTPException(409, 'Only failed research can resume; request reassessment after rejection or review')
        if run.is_outdated or run.profile_version != candidate.profile_version:
            raise HTTPException(409, 'Candidate facts changed since this run failed. Request a new reassessment instead of resuming.')
        assignment = db.scalar(select(DepartmentAssignment).where(
            DepartmentAssignment.assessment_id == run.id,
            DepartmentAssignment.state == 'failed').order_by(DepartmentAssignment.id.desc()))
        if assignment and not run.approved_ids:
            coordination.assignment_action(db, assignment.id, 'retry')
            db.commit()
            background.add_task(coordination.run_worker)
            return {'status': 'queued', 'assessment_id': run.id}
        if not run.approved_ids and db.scalar(select(DepartmentAssignment.id).where(DepartmentAssignment.assessment_id == run.id)):
            raise HTTPException(409, 'Use Departments to recover eligible assignments or request versioned reassessment')
        approved = bool(run.approved_ids)
        if approved and run.approved_profile_version is not None and run.approved_profile_version != candidate.profile_version:
            raise HTTPException(409, 'Prior approval does not match the current profile version. Request reassessment.')
        changed = db.execute(
            update(Candidate)
            .where(
                Candidate.id == cid,
                Candidate.current_status == 'failed',
                Candidate.profile_version == run.profile_version,
            )
            .values(current_status='approved' if approved else 'queued', error=None, active_run_id=run.id)
        )
        if changed.rowcount != 1:
            db.rollback()
            raise HTTPException(409, 'Research already resumed or profile changed')
        run.status = 'approved' if approved else 'queued'
        run.error = None
        log(db, cid, 'System', f'Resuming unchanged assessment v{run.version} checkpoints with existing budget.')
        append_timeline(db, cid, 'assessment_resumed', 'System', f'Resumed unchanged interrupted assessment v{run.version}.', assessment_id=run.id, profile_version=run.profile_version)
        db.commit()
        if approved:
            background.add_task(draft_research_candidate, cid, run.id, run.profile_version)
        else:
            background.add_task(process_research_candidate, cid, run.id, run.profile_version)
        return {'status': 'queued', 'assessment_id': run.id}
    matches = list(db.scalars(select(UniversityMatch).where(UniversityMatch.candidate_id == cid)))
    approved = len(matches) == 10 and all(m.is_approved_by_human for m in matches)
    changed = db.execute(update(Candidate).where(Candidate.id == cid, Candidate.current_status.in_(['failed', 'rejected'])).values(current_status='approved' if approved else 'queued', error=None))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Only failed or rejected candidates can be retried')
    db.execute(delete(GeneratedDossier).where(GeneratedDossier.candidate_id == cid))
    if not approved:
        db.execute(delete(UniversityMatch).where(UniversityMatch.candidate_id == cid))
        db.execute(delete(OpportunityScore).where(OpportunityScore.candidate_id == cid))
    log(db, cid, 'System', 'Retry requested.')
    db.commit()
    background.add_task(draft_candidate if approved else process_candidate, cid)
    return {'status': 'queued'}

@app.post('/checks')
def live_check(payload: CheckRequest, db: Session = Depends(get_db)):
    check = RegulatoryCheck(**query_anabin_on_demand(**payload.model_dump()))
    db.add(check)
    db.commit()
    return record(check)

@app.get('/candidates/{cid}/export/{format}')
def export(cid: int, format: str, assessment_id: int | None = None, db: Session = Depends(get_db)):
    if format not in ('pdf', 'docx'):
        raise HTTPException(422, 'Choose pdf or docx')
    candidate = require_candidate(db, cid)
    run = get_run(db, cid, assessment_id) if assessment_id is not None else get_run(db, cid)
    if assessment_id is not None and run is None:
        raise HTTPException(404, 'Assessment not found for this candidate')
    if run is not None:
        if run.status != 'completed':
            raise HTTPException(409, 'Complete the approval and drafting workflow for this assessment before exporting')
        dossiers = list(db.scalars(
            select(GeneratedDossier).where(
                GeneratedDossier.candidate_id == cid,
                GeneratedDossier.run_id == run.id,
            )
        ))
        if not dossiers and run.version == 1:
            dossiers = list(db.scalars(
                select(GeneratedDossier).where(
                    GeneratedDossier.candidate_id == cid,
                    GeneratedDossier.run_id.is_(None),
                )
            ))
        export_mode = run.mode or candidate.mode
    else:
        if candidate.current_status != 'completed':
            raise HTTPException(409, 'Complete the approval and drafting workflow before exporting')
        dossiers = list(db.scalars(select(GeneratedDossier).where(GeneratedDossier.candidate_id == cid)))
        export_mode = candidate.mode
    content = f'Execution mode: {export_mode.upper()}\nDrafts require human review. University approval is not an admission or recognition decision.\n\n' + '\n\n'.join(d.document_type.replace('_', ' ').upper() + '\n' + d.content for d in dossiers)
    if format == 'pdf':
        data, mime = compile_premium_watermarked_pdf(candidate.name, content), 'application/pdf'
    else:
        data, mime = compile_editable_word_doc(candidate.name, content), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    return StreamingResponse(BytesIO(data), media_type=mime, headers={'Content-Disposition': f'attachment; filename="candidate-{cid}-dossier.{format}"'})

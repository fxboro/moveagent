"""Persisted Chief of Staff dispatch, one leased local worker, and accountable handoffs."""
import json
import uuid
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from fastapi import HTTPException
from .database import SessionLocal
from .models import (
    AssignmentEvent, Candidate, DepartmentAssignment, DispatchControl, Evidence,
    ResearchRun, now,
)
from .departments import DEPARTMENTS, REGISTRY
from .assignment_scope import CURRENT_ASSIGNMENT, StaleAssignment, assignment_scope, lease_deadline
from .agent_loop import MAX_SECONDS, MAX_STEPS, MAX_TOKENS
from .case_memory import append_timeline, facts_at_profile_version
from . import research_workflow as workflow

STATES = ('queued', 'running', 'waiting_for_information', 'waiting_for_review',
          'blocked', 'failed', 'completed', 'cancelled')
TRANSITIONS = {
    'queued': {'running', 'blocked', 'cancelled'},
    'running': {'queued', 'completed', 'waiting_for_information', 'waiting_for_review', 'blocked', 'failed', 'cancelled'},
    'waiting_for_information': {'queued', 'cancelled'},
    'waiting_for_review': {'completed', 'cancelled'},
    'blocked': {'queued', 'cancelled'},
    'failed': {'queued', 'cancelled'},
    'completed': set(), 'cancelled': set(),
}
BUDGET = {'max_steps': MAX_STEPS, 'max_tokens': MAX_TOKENS, 'max_seconds': MAX_SECONDS}


def director_only():
    if CURRENT_ASSIGNMENT.get() is not None:
        raise HTTPException(403, 'Agent execution cannot authorize director actions')


def lock(db):
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')


def add_event(db, assignment, event_type, summary, actor='Chief of Staff', previous=None):
    db.add(AssignmentEvent(
        assignment_id=assignment.id, actor=actor, event_type=event_type,
        from_state=previous, to_state=assignment.state, summary=summary,
    ))
    if assignment.candidate_id is not None:
        append_timeline(
            db, assignment.candidate_id, 'department_' + event_type, actor, summary,
            assessment_id=assignment.assessment_id, profile_version=assignment.profile_version,
            details={'assignment_id': assignment.id, 'department_id': assignment.department_id},
        )


def transition(db, assignment, state, summary, actor='Chief of Staff'):
    if state not in TRANSITIONS[assignment.state]:
        raise HTTPException(409, f'Illegal assignment transition: {assignment.state} -> {state}')
    previous = assignment.state
    assignment.state, assignment.updated_at = state, now()
    add_event(db, assignment, state, summary, actor=actor, previous=previous)


def scope_current(db, assignment):
    if assignment.scope != 'candidate':
        return False
    candidate, run = db.get(Candidate, assignment.candidate_id), db.get(ResearchRun, assignment.assessment_id)
    return bool(candidate and run and run.candidate_id == candidate.id
                and candidate.active_run_id == run.id and not run.is_outdated
                and candidate.profile_version == run.profile_version == assignment.profile_version
                and (run.mode or candidate.mode) == assignment.mode)


def budget_available(db, assignment):
    run = db.get(ResearchRun, assignment.assessment_id)
    return bool(run and run.steps < MAX_STEPS and run.tokens < MAX_TOKENS
                and run.elapsed_seconds < MAX_SECONDS)


def enqueue(db, candidate, run, department_id='university_placement', dependency_ids=()):
    role = REGISTRY.get(department_id)
    if not role or not role['enabled']:
        raise HTTPException(409, 'Department is planned and has no implemented assignment handler')
    if run.candidate_id != candidate.id or candidate.active_run_id != run.id or run.is_outdated or run.profile_version != candidate.profile_version:
        raise HTTPException(409, 'Dispatch requires the current unchanged assessment')
    dependencies = list(dependency_ids)
    if role['handler'] == 'verify' and len(dependencies) != 1:
        raise HTTPException(409, 'QA requires one completed research assignment handoff')
    for dependency_id in dependencies:
        dependency = db.get(DepartmentAssignment, dependency_id)
        owner = 'university_placement' if role['handler'] == 'verify' else 'candidate_intelligence'
        if not dependency or dependency.assessment_id != run.id or dependency.candidate_id != candidate.id or dependency.state != 'completed' or dependency.department_id != owner:
            raise HTTPException(409, 'Dependency must be completed in the same case and assessment')
    ids = [f.id for f in facts_at_profile_version(db, candidate.id, run.profile_version)]
    evidence = list(db.scalars(select(Evidence.id).where(Evidence.run_id == run.id)))
    result = db.execute(insert(DepartmentAssignment).values(
        department_id=department_id, scope='candidate', candidate_id=candidate.id,
        assessment_id=run.id, profile_version=run.profile_version, mode=run.mode or candidate.mode,
        objective=('Prepare a sourced intake brief and hand it to the Chief; never overwrite facts.'
                   if role['handler'] == 'intake' else
                   'Independently verify research and request director review.' if role['handler'] == 'verify'
                   else 'Research conditional options from the Chief of Staff route plan.'),
        fact_ids=json.dumps(ids), evidence_ids=json.dumps(evidence), dependency_ids=json.dumps(dependencies),
        priority=0, due_at=candidate.due_at, budget=json.dumps(BUDGET), state='queued',
        next_action='Local worker will claim this task unless dispatch is paused.',
        created_at=now(), updated_at=now(),
    ).on_conflict_do_nothing(index_elements=['assessment_id', 'department_id']))
    assignment = db.scalar(select(DepartmentAssignment).where(
        DepartmentAssignment.assessment_id == run.id, DepartmentAssignment.department_id == department_id))
    if result.rowcount:
        justification = ''
        if role['handler'] == 'research' and run.plan:
            plan = json.loads(run.plan)
            justification = ' Opened because: ' + '; '.join(
                f"{r['track']}: {r['rationale']}" for r in plan['recommendations'])
            assignment.objective += justification
        add_event(db, assignment, 'assigned', f"Assigned {role['name']} for assessment {run.id}, profile v{run.profile_version}." + justification)
    return assignment


def assignment_record(db, assignment):
    role = REGISTRY[assignment.department_id]
    run = db.get(ResearchRun, assignment.assessment_id) if assignment.assessment_id else None
    return {
        'id': assignment.id, 'department_id': assignment.department_id, 'owner': role['name'],
        'scope': assignment.scope, 'business_key': assignment.business_key,
        'candidate_id': assignment.candidate_id, 'assessment_id': assignment.assessment_id,
        'profile_version': assignment.profile_version, 'mode': assignment.mode,
        'objective': assignment.objective, 'fact_ids': json.loads(assignment.fact_ids),
        'evidence_ids': json.loads(assignment.evidence_ids), 'dependency_ids': json.loads(assignment.dependency_ids),
        'priority': assignment.priority, 'due_at': assignment.due_at, 'budget': json.loads(assignment.budget),
        'state': assignment.state, 'attempts': assignment.attempts, 'max_attempts': assignment.max_attempts,
        'result': json.loads(assignment.result) if assignment.result else None,
        'blocker': assignment.blocker, 'next_action': assignment.next_action,
        'created_at': assignment.created_at, 'updated_at': assignment.updated_at,
        'can_retry': assignment.state == 'failed' and assignment.attempts < assignment.max_attempts
                     and scope_current(db, assignment) and budget_available(db, assignment),
        'can_resume': assignment.state in ('blocked', 'waiting_for_information')
                      and assignment.attempts < assignment.max_attempts
                      and scope_current(db, assignment) and budget_available(db, assignment)
                      and not (role['handler'] == 'verify' and run and run.stage == 'review'),
    }


def dispatch_record(db):
    control = db.get(DispatchControl, 1)
    return {'paused': control.paused, 'worker_active': bool(
        control.lease_token and control.lease_until and control.lease_until > now()),
        'max_workers': 1, 'max_claims_per_wake': 18}


def department_detail(db, department_id):
    role = REGISTRY.get(department_id)
    if role is None:
        raise HTTPException(404, 'Department not found')
    assignments = list(db.scalars(select(DepartmentAssignment).where(
        DepartmentAssignment.department_id == department_id).order_by(DepartmentAssignment.id.desc())))
    events = list(db.scalars(select(AssignmentEvent).join(DepartmentAssignment).where(
        DepartmentAssignment.department_id == department_id).order_by(AssignmentEvent.id)))
    return {'department': role, 'assignments': [assignment_record(db, a) for a in assignments],
            'events': [{key: getattr(e, key) for key in
                        ('id', 'assignment_id', 'actor', 'event_type', 'from_state', 'to_state', 'summary', 'created_at')}
                       for e in events]}


def list_departments(db):
    rows = list(db.scalars(select(DepartmentAssignment).order_by(DepartmentAssignment.id)))
    departments = []
    for role in DEPARTMENTS:
        owned = [a for a in rows if a.department_id == role['id']]
        pending = [a for a in owned if a.state not in ('completed', 'cancelled')]
        outcomes = [a for a in owned if a.state not in ('queued', 'running')]
        departments.append({
            **role, 'active_count': sum(a.state in ('queued', 'running') for a in owned),
            'blocked_count': sum(a.state in ('blocked', 'failed', 'waiting_for_information') for a in owned),
            'oldest_pending_at': min((a.created_at for a in pending), default=None),
            'last_outcome': max(outcomes, key=lambda a: a.updated_at).state if outcomes else None,
        })
    return {'departments': departments, 'dispatch': dispatch_record(db)}


def claim_next(execution_mode):
    with SessionLocal() as db:
        lock(db)
        control = db.get(DispatchControl, 1)
        timestamp = now()
        if control.paused or (control.lease_token and control.lease_until and control.lease_until > timestamp):
            return None
        interrupted = list(db.scalars(select(DepartmentAssignment).where(DepartmentAssignment.state == 'running')))
        for assignment in interrupted:
            if assignment.lease_until and assignment.lease_until > timestamp:
                return None
            state = 'queued' if assignment.attempts < assignment.max_attempts else 'failed'
            transition(db, assignment, state, 'Worker interrupted; preserved checkpoints and tool receipts.')
            assignment.blocker = 'Worker lease expired.'
            assignment.next_action = 'Resume from persisted receipts.' if state == 'queued' else 'Retry limit reached; request reassessment.'
            assignment.lease_token = assignment.lease_until = None
        db.flush()
        queued = list(db.scalars(select(DepartmentAssignment).where(
            DepartmentAssignment.state == 'queued', DepartmentAssignment.mode == execution_mode
        ).order_by(DepartmentAssignment.priority.desc(), DepartmentAssignment.id)))
        for assignment in queued:
            if assignment.department_id not in REGISTRY or not REGISTRY[assignment.department_id]['enabled']:
                transition(db, assignment, 'blocked', 'Department has no implemented handler.')
                assignment.blocker, assignment.next_action = 'Department is planned.', 'Wait for an implemented handler.'
                continue
            if not scope_current(db, assignment):
                transition(db, assignment, 'blocked', 'Assessment or profile is outdated; no current case write permitted.')
                assignment.blocker, assignment.next_action = 'Stale assessment/profile.', 'Request versioned reassessment.'
                continue
            if not budget_available(db, assignment) or assignment.attempts >= assignment.max_attempts:
                transition(db, assignment, 'blocked', 'Shared assessment budget or retry limit exhausted.')
                assignment.blocker, assignment.next_action = 'Run limit exhausted.', 'Review evidence and request a new focused assessment.'
                continue
            dependencies = [db.get(DepartmentAssignment, value) for value in json.loads(assignment.dependency_ids)]
            if any(not value or value.assessment_id != assignment.assessment_id or value.state != 'completed' for value in dependencies):
                transition(db, assignment, 'blocked', 'An assessment dependency is not completed.')
                assignment.blocker, assignment.next_action = 'Dependency incomplete.', 'Resolve the dependency before resuming.'
                continue
            token = uuid.uuid4().hex
            assignment.lease_token, assignment.lease_until = token, lease_deadline()
            assignment.attempts += 1
            assignment.blocker, assignment.next_action = None, 'Worker executing within the shared assessment budget.'
            transition(db, assignment, 'running', f"Local worker claimed attempt {assignment.attempts}.")
            control.lease_token, control.lease_until = token, assignment.lease_until
            candidate = db.get(Candidate, assignment.candidate_id)
            run = db.get(ResearchRun, assignment.assessment_id)
            candidate.responsible_role = REGISTRY[assignment.department_id]['name']
            candidate.error = run.error = None
            if REGISTRY[assignment.department_id]['handler'] == 'research' and run.stage not in ('verify', 'review'):
                candidate.current_status, run.status = 'queued', 'queued'
            elif REGISTRY[assignment.department_id]['handler'] == 'intake':
                candidate.current_status = run.status = 'queued'
            elif REGISTRY[assignment.department_id]['handler'] == 'verify' and run.stage == 'verify':
                candidate.current_status = run.status = 'verifying'
            db.commit()
            return assignment.id, token
        control.lease_token = control.lease_until = None
        db.commit()
        return None


def execute_claim(assignment_id, token):
    try:
        with assignment_scope(assignment_id, token):
            with SessionLocal() as db:
                assignment = db.get(DepartmentAssignment, assignment_id)
                cid, rid, pv = assignment.candidate_id, assignment.assessment_id, assignment.profile_version
                handler = REGISTRY[assignment.department_id]['handler']
                stage = db.get(ResearchRun, rid).stage
            if handler == 'research' and stage not in ('verify', 'review'):
                workflow.process_research_candidate(cid, rid, pv, stop_after_research=True)
            elif handler == 'intake':
                from .intelligence import process_intake, plan_from_brief
                process_intake(cid, rid)
                plan_from_brief(cid, rid)
            elif handler == 'verify' and stage != 'review':
                workflow.verify_research_candidate(cid, rid)
            with SessionLocal() as db:
                assignment, run = db.get(DepartmentAssignment, assignment_id), db.get(ResearchRun, rid)
                if run.status == 'failed':
                    raise RuntimeError(run.error or 'Research handler failed; inspect the case audit.')
                if handler == 'intake':
                    assignment.result = json.dumps({'assessment_id': rid, 'output_contract': 'IntakeBrief',
                                                    'recipient': 'Chief of Staff', 'decision_request': False})
                    assignment.next_action = 'Chief dispatches justified research; director reviews proposed facts and route-scoped questions.'
                    transition(db, assignment, 'completed', 'Intake brief handed to Chief; questions routed to director inbox.', actor='Candidate Intelligence')
                    if run.plan:
                        enqueue(db, db.get(Candidate, cid), run, 'university_placement', (assignment.id,))
                    else:
                        db.get(Candidate, cid).responsible_role = 'Managing director'
                elif handler == 'research':
                    if not run.proposals or run.stage not in ('verify', 'review'):
                        raise RuntimeError('Research handler did not persist its output contract.')
                    assignment.evidence_ids = json.dumps(list(db.scalars(select(Evidence.id).where(Evidence.run_id == rid))))
                    assignment.result = json.dumps({'assessment_id': rid, 'output_contract': 'ResearchProposal',
                                                    'evidence_ids': json.loads(assignment.evidence_ids)})
                    assignment.next_action = 'QA owns the persisted verification handoff.'
                    transition(db, assignment, 'completed', 'Research output and evidence handed to Quality Assurance.', actor='University Placement')
                    enqueue(db, db.get(Candidate, cid), run, 'quality_assurance', (assignment.id,))
                else:
                    if run.stage != 'review' or not run.verification:
                        raise RuntimeError('QA handler did not persist its output contract.')
                    state = 'waiting_for_review' if run.status == 'awaiting_approval' else 'waiting_for_information'
                    assignment.result = json.dumps({'assessment_id': rid, 'output_contract': 'VerificationReport',
                                                    'decision_request': True, 'case_status': run.status})
                    assignment.next_action = 'Director: review evidence and conditional options in the case inbox.' if state == 'waiting_for_review' else 'Director: supply missing facts or refresh sources; reassess when material facts change.'
                    assignment.blocker = None if state == 'waiting_for_review' else 'QA found missing source support or demonstration limitations.'
                    transition(db, assignment, state, 'QA returned a decision request to the managing director; nothing approved.', actor='Quality Assurance')
                    db.get(Candidate, cid).responsible_role = 'Managing director'
                assignment.lease_token = assignment.lease_until = None
                control = db.get(DispatchControl, 1)
                control.lease_token = control.lease_until = None
                db.commit()
    except Exception as exc:
        # Record failures outside the fenced context; stale workers must not write case state.
        with SessionLocal() as db:
            lock(db)
            assignment = db.get(DepartmentAssignment, assignment_id)
            if not assignment or assignment.state != 'running' or assignment.lease_token != token:
                return
            stale = isinstance(exc, StaleAssignment) or not scope_current(db, assignment)
            message = 'Assignment lease or assessment/profile is stale.' if stale else 'Department handler failed; inspect assessment audit and retry eligible work.'
            transition(db, assignment, 'blocked' if stale else 'failed', message, actor='System')
            assignment.blocker, assignment.next_action = message, 'Request reassessment.' if stale else 'Retry from persisted checkpoints within unchanged run limits.'
            if not stale:
                candidate, run = db.get(Candidate, assignment.candidate_id), db.get(ResearchRun, assignment.assessment_id)
                reason = run.error or (str(exc) if isinstance(exc, RuntimeError) else f'{type(exc).__name__}: {message}')
                candidate.current_status, candidate.error = 'failed', reason
                run.status, run.error = 'failed', reason
                assignment.blocker = reason
                append_timeline(db, candidate.id, 'department_failed', 'System', reason,
                                assessment_id=run.id, profile_version=run.profile_version,
                                details={'assignment_id': assignment.id})
            assignment.lease_token = assignment.lease_until = None
            control = db.get(DispatchControl, 1)
            if control.lease_token == token:
                control.lease_token = control.lease_until = None
            db.commit()


def run_worker():
    from .agents import mode
    for _ in range(18):
        claim = claim_next(mode())
        if claim is None:
            break
        execute_claim(*claim)


def assignment_action(db, assignment_id, action):
    director_only()
    assignment = db.get(DepartmentAssignment, assignment_id)
    if assignment is None:
        raise HTTPException(404, 'Assignment not found')
    if action == 'cancel':
        transition(db, assignment, 'cancelled', 'Director cancelled this assignment; completed work remains preserved.', actor='Managing director')
        control = db.get(DispatchControl, 1)
        if control.lease_token == assignment.lease_token:
            control.lease_token = control.lease_until = None
        assignment.lease_token = assignment.lease_until = None
        assignment.next_action = 'Cancelled; history retained. Request reassessment for new work.'
        if scope_current(db, assignment):
            candidate, run = db.get(Candidate, assignment.candidate_id), db.get(ResearchRun, assignment.assessment_id)
            if candidate.current_status in ('queued', 'researching', 'verifying'):
                candidate.current_status = run.status = 'failed'
                candidate.error = run.error = 'Director cancelled the assignment. Request reassessment for new work.'
            elif assignment.department_id == 'quality_assurance' and candidate.current_status == 'awaiting_approval':
                candidate.current_status = run.status = 'needs_review'
    else:
        eligible = {'failed'} if action == 'retry' else {'blocked', 'waiting_for_information'}
        if assignment.state not in eligible or not scope_current(db, assignment):
            raise HTTPException(409, 'Assignment is not eligible or its assessment/profile is outdated')
        if assignment.attempts >= assignment.max_attempts or not budget_available(db, assignment):
            raise HTTPException(409, 'Shared run budget or bounded retry limit exhausted')
        if assignment.department_id == 'quality_assurance' and db.get(ResearchRun, assignment.assessment_id).stage == 'review':
            raise HTTPException(409, 'Completed QA requires new facts or fresh research through versioned reassessment')
        transition(db, assignment, 'queued', 'Director requested checkpoint-preserving continuation.', actor='Managing director')
        assignment.blocker, assignment.next_action = None, 'Queued for the local worker.'
    db.flush()
    return assignment_record(db, assignment)

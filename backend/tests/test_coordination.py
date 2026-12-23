import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError

from backend import agent_loop, coordination, research_workflow as workflow
from backend.app import app
from backend.assignment_scope import StaleAssignment, assignment_scope
from backend.database import Base, SessionLocal
from backend.migrations import (
    DEPARTMENT_COORDINATION_MIGRATION, downgrade_department_coordination,
    upgrade_case_inbox, upgrade_candidate_memory, upgrade_department_coordination,
)
from backend.models import (
    AgentCheckpoint, AssignmentEvent, Candidate, DepartmentAssignment,
    DispatchControl, ResearchRun, ToolExecution,
)
from backend.research_tools import ResearchTools
from backend.schemas import (
    IntakeAnalysis, ResearchProposal, RoutePlan, UniversityProgrammeResearchProposal,
    VerificationReport,
)

PROFILE = {
    'name': 'Coordination Synthetic Degree',
    'raw_cv_text': 'BSc computer science. Synthetic degree case seeking postgraduate study in Germany.',
    'language_level': 'B1',
}
QUOTE = 'Applicants must provide evidence of their qualification for assessment.'
PLAN = {
    'scores': dict(direct_work_score=50, masters_placement_score=70, bachelors_placement_score=30,
                   ausbildung_placement_score=40, strategic_monetization_flag='Synthetic only'),
    'recommendations': [dict(track='masters', rationale='Research a conditional degree route.',
                            priority='primary', prerequisites_to_check=['Verify qualifications'])],
    'combination_strategy': 'Research degree requirements; all recommendations remain conditional.',
    'missing_profile_information': ['Official transcript'],
}


def degree_provider(rid, stage, instruction, payload, schema, tools, allowed):
    if stage == 'intake':
        return IntakeAnalysis(interests=[dict(track='masters', document_ref='cv', source_quote=payload['cv'])],
                              conflicts=[], questions=[], limitations=['Synthetic provider double.'])
    if stage == 'plan':
        return RoutePlan.model_validate(PLAN)
    if stage == 'university_programmes':
        document = tools.store_document('https://www.daad.de/en/', 'Synthetic official requirement', QUOTE, [], 'http')
        eid = tools.save_evidence(document['document_id'], QUOTE, QUOTE)['evidence_id']
        return UniversityProgrammeResearchProposal.model_validate({
            'options': [dict(id='degree-option', track='masters', title='Synthetic degree option',
                             institution_or_authority='Synthetic institution',
                             rationale='Conditional programme-level research for a synthetic degree.',
                             requirements=[dict(claim=QUOTE, evidence_ids=[eid],
                                                candidate_fact='BSc computer science.', assessment='potential_match')],
                             next_steps=['Verify the transcript'], unresolved_questions=['Credit equivalence unknown'],
                             programme=dict(
                                 institution=dict(value='Synthetic institution', evidence_ids=[eid]),
                                 degree=dict(value='Master of Science', evidence_ids=[eid]),
                                 intake=dict(value='Winter 2027', evidence_ids=[eid]),
                                 application_channel=dict(value='Institution portal', evidence_ids=[eid]),
                                 subject_requirements=[], credit_requirements=[],
                                 credit_equivalence=dict(value=None, evidence_ids=[]),
                                 language_requirements=[], fees=[], deadlines=[],
                                 candidate_evidence=['BSc computer science.'], gaps=[],
                                 next_action='Confirm transcript requirements.',
                             ))],
            'unavailable_tracks': [], 'unavailable_reasons': [],
            'limitations': ['Synthetic test source; no final eligibility decision.'],
        })
    if stage == 'research':
        return ResearchProposal.model_validate({
            'options': [], 'unavailable_tracks': [], 'limitations': [],
        })
    assert stage == 'verify'
    assert payload['evidence']
    proposal = payload['proposal']
    return VerificationReport(reviews=[
        dict(option_id=option['id'], requirement_index=index, verdict='supported',
             reason='Exact synthetic source support.')
        for option in proposal['options']
        for index, _ in enumerate(option['requirements'])
    ],
                              limitations=['Candidate fit remains conditional.'])


def paused_case(client):
    assert client.post('/dispatch/control', json={'action': 'pause'}).status_code == 200
    # Persist a Phase 3-style queued assessment to retain adapter/recovery coverage.
    from backend.agents import mode
    from backend.case_memory import seed_intake_memory
    with SessionLocal() as db:
        candidate = Candidate(**PROFILE, mode=mode())
        db.add(candidate)
        db.flush()
        cid = candidate.id
        run = ResearchRun(candidate_id=cid, profile_version=candidate.profile_version, mode=candidate.mode)
        db.add(run)
        db.flush()
        rid = candidate.active_run_id = run.id
        seed_intake_memory(db, candidate, rid)
        assignment = coordination.enqueue(db, candidate, run)
        db.commit()
        return cid, rid, assignment.id


def release_pause():
    with SessionLocal() as db:
        db.get(DispatchControl, 1).paused = False
        db.commit()


def test_duplicate_dispatch_atomic_claim_and_research_qa_director_trail(monkeypatch):
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setattr(workflow, 'run_loop', degree_provider)
    with TestClient(app) as client:
        cid, rid, aid = paused_case(client)

        def duplicate(_):
            with SessionLocal() as db:
                coordination.lock(db)
                assignment = coordination.enqueue(db, db.get(Candidate, cid), db.get(ResearchRun, rid))
                db.commit()
                return assignment.id

        with ThreadPoolExecutor(max_workers=4) as pool:
            assert set(pool.map(duplicate, range(8))) == {aid}
        assert client.post(f'/candidates/{cid}/assignments').json()['id'] == aid
        registry = client.get('/departments').json()
        assert len(registry['departments']) == 9
        assert {d['name'] for d in registry['departments'] if d['enabled']} == {'Candidate Intelligence', 'University Placement', 'Quality Assurance'}
        release_pause()
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = [claim for claim in pool.map(lambda _: coordination.claim_next('live'), range(4)) if claim]
        assert len(claims) == 1
        coordination.execute_claim(*claims[0])
        coordination.run_worker()

        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'awaiting_approval'
        assert detail['research']['approved_ids'] == []
        assert detail['dossiers'] == []
        with SessionLocal() as db:
            assignments = list(db.scalars(select(DepartmentAssignment).where(DepartmentAssignment.assessment_id == rid).order_by(DepartmentAssignment.id)))
            research, qa = assignments
            assert research.state == 'completed' and qa.state == 'waiting_for_review'
            assert json.loads(qa.dependency_ids) == [research.id]
            assert json.loads(qa.evidence_ids) == json.loads(research.evidence_ids)
            assert json.loads(qa.result)['decision_request'] is True
            trail = list(db.scalars(select(AssignmentEvent).where(AssignmentEvent.assignment_id == research.id)))
            assert [e.event_type for e in trail] == ['assigned', 'running', 'completed']
            assert client.post(f'/assignments/{research.id}/actions', json={'action': 'retry'}).status_code == 409
        assert any(e['event_type'] == 'department_waiting_for_review' for e in detail['case_record']['timeline'])
        queue = client.get('/departments/quality_assurance').json()
        assert any(e['actor'] == 'Chief of Staff' and e['assignment_id'] == qa.id for e in queue['events'])
        assert 'raw_cv_text' not in json.dumps(queue)
        with SessionLocal() as db:
            db.get(DepartmentAssignment, qa.id).state = 'running'
            db.commit()
        assert client.post(f'/candidates/{cid}/research/approve', json={
            'option_ids': ['degree-option'], 'acknowledge_uncertainty': True,
            'review_note': 'Director must wait for the persisted QA handoff.',
        }).status_code == 409
        with SessionLocal() as db:
            db.get(DepartmentAssignment, qa.id).state = 'waiting_for_review'
            db.commit()


def test_qa_retry_reuses_research_and_clears_the_resolved_failure(monkeypatch):
    stages = []

    def provider(*args):
        stage = args[1]
        stages.append(stage)
        if stage == 'verify' and stages.count('verify') == 1:
            raise RuntimeError('Synthetic QA interruption')
        return degree_provider(*args)

    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setattr(workflow, 'run_loop', provider)
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'failed'
        with SessionLocal() as db:
            rid = db.get(Candidate, cid).active_run_id
            qa = db.scalar(select(DepartmentAssignment).where(
                DepartmentAssignment.assessment_id == rid, DepartmentAssignment.department_id == 'quality_assurance'))
        assert client.post(f'/assignments/{qa.id}/actions', json={'action': 'retry'}).status_code == 200
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'awaiting_approval'
        assert detail['error'] is None
        assert stages == ['intake', 'plan', 'university_programmes', 'verify', 'verify']
        with SessionLocal() as db:
            assert db.get(ResearchRun, rid).error is None
            assert db.get(DepartmentAssignment, qa.id).attempts == 2


def test_lease_recovery_fences_old_worker_and_keeps_completed_receipts():
    with TestClient(app) as client:
        cid, rid, aid = paused_case(client)
        release_pause()
        first = coordination.claim_next('demo')
        assert first and first[0] == aid
        with SessionLocal() as db:
            db.add(AgentCheckpoint(run_id=rid, stage='plan', messages='[]', result=json.dumps(PLAN)))
            db.add(ToolExecution(run_id=rid, stage='plan', call_id='done', name='request_human_review',
                                 arguments='{"question":"Transcript?"}', result='{"requires_human_review":true}'))
            db.get(DepartmentAssignment, aid).lease_until = '2000-01-01T00:00:00+00:00'
            db.get(DispatchControl, 1).lease_until = '2000-01-01T00:00:00+00:00'
            db.commit()
        second = coordination.claim_next('demo')
        assert second and second[0] == aid and second[1] != first[1]
        with pytest.raises(StaleAssignment):
            with assignment_scope(*first), SessionLocal() as db:
                db.get(ResearchRun, rid).proposals = '{}'
                db.commit()
        coordination.execute_claim(*first)
        coordination.execute_claim(*second)
        coordination.run_worker()
        with SessionLocal() as db:
            assert db.get(DepartmentAssignment, aid).state == 'completed'
            assert db.get(DepartmentAssignment, aid).attempts == 2
            assert db.scalar(select(ToolExecution).where(ToolExecution.run_id == rid)).result
            assert db.scalar(select(AgentCheckpoint).where(AgentCheckpoint.run_id == rid)).result == json.dumps(PLAN)
        assert client.get(f'/candidates/{cid}').json()['research']['approved_ids'] == []


def test_interrupted_tool_transcript_reuses_receipt_and_model_cannot_approve(monkeypatch):
    monkeypatch.setenv('MODEL_BIND_LEGACY_DEFAULT', '1')
    with TestClient(app) as client:
        _, rid, _ = paused_case(client)
        release_pause()
        claim = coordination.claim_next('demo')
        call = {'id': 'stored-tool', 'type': 'function',
                'function': {'name': 'request_human_review', 'arguments': '{"question":"Transcript?"}'}}
        with SessionLocal() as db:
            db.add(AgentCheckpoint(run_id=rid, stage='plan', messages=json.dumps([
                {'role': 'user', 'content': 'Synthetic case'}, {'role': 'assistant', 'tool_calls': [call]},
            ])))
            db.add(ToolExecution(run_id=rid, stage='plan', call_id='stored-tool', name='request_human_review',
                                 arguments=call['function']['arguments'], result='{"requires_human_review":true}'))
            db.commit()

        def response(name, payload):
            return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(
                model_dump=lambda **_: {'role': 'assistant', 'tool_calls': [
                    {'id': name, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(payload)}},
                ]}))])

        model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(side_effect=[
            response('approve', {}), response('finish_stage', PLAN),
        ]))))
        tools = Mock()
        with assignment_scope(*claim):
            result = agent_loop.run_loop(rid, 'plan', 'Plan only', PROFILE, RoutePlan, tools,
                                         ('request_human_review',), model)
            with pytest.raises(HTTPException) as denied:
                coordination.director_only()
            assert denied.value.status_code == 403
        assert result.recommendations[0].track == 'masters'
        tools.execute.assert_not_called()
        offered = model.chat.completions.create.call_args.kwargs['tools']
        assert {tool['function']['name'] for tool in offered} == {'request_human_review', 'finish_stage'}
        with SessionLocal() as db:
            denied_receipt = db.scalar(select(ToolExecution).where(ToolExecution.run_id == rid, ToolExecution.call_id == 'approve'))
            assert 'unavailable' in denied_receipt.result
            assert db.get(ResearchRun, rid).approved_ids is None
        coordination.execute_claim(*claim)
        coordination.run_worker()


def test_outdated_assessment_and_profile_cannot_write_current_case():
    with TestClient(app) as client:
        cid, rid, aid = paused_case(client)
        release_pause()
        claim = coordination.claim_next('demo')
        with SessionLocal() as db:
            candidate = db.get(Candidate, cid)
            candidate.profile_version = 2
            new_run = ResearchRun(candidate_id=cid, version=2, profile_version=2, mode='demo')
            db.add(new_run)
            db.flush()
            candidate.active_run_id = new_run.id
            candidate.current_status = 'needs_review'
            db.commit()
        coordination.execute_claim(*claim)
        with SessionLocal() as db:
            assert db.get(DepartmentAssignment, aid).state == 'blocked'
            assert db.get(Candidate, cid).current_status == 'needs_review'
            assert db.get(ResearchRun, rid).proposals is None
            assert db.scalar(select(AgentCheckpoint.id).where(AgentCheckpoint.run_id == rid)) is None
        assert client.post(f'/assignments/{aid}/actions', json={'action': 'resume'}).status_code == 409


def test_fact_change_during_work_allows_reassessment_without_stale_worker_writes():
    with TestClient(app) as client:
        cid, rid, aid = paused_case(client)
        release_pause()
        claim = coordination.claim_next('demo')
        response = client.post(f'/candidates/{cid}/facts', json={
            'category': 'education', 'label': 'Transcript status', 'value': 'Transcript received',
            'origin': 'candidate_statement', 'verification_state': 'self_reported',
        })
        assert response.status_code == 201
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'needs_review'
        coordination.execute_claim(*claim)
        assert client.post(f'/candidates/{cid}/assessments/reassess',
                           json={'expected_profile_version': 2}).status_code == 202
        with SessionLocal() as db:
            assert db.get(DepartmentAssignment, aid).state == 'blocked'
            assert db.get(ResearchRun, rid).proposals is None
            assert db.get(Candidate, cid).active_run_id != rid


def test_pause_restart_cancellation_and_retry_limits_are_persistent():
    with TestClient(app) as client:
        cid, rid, aid = paused_case(client)
        assert coordination.claim_next('demo') is None
    with TestClient(app) as client:
        assert client.get('/departments').json()['dispatch']['paused'] is True
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'queued'
        assert client.post(f'/assignments/{aid}/actions', json={'action': 'cancel'}).status_code == 200
        assert client.post(f'/candidates/{cid}/retry').status_code == 409
        assert client.post(f'/assignments/{aid}/actions', json={'action': 'resume'}).status_code == 409
        _, rid2, aid2 = paused_case(client)
        with SessionLocal() as db:
            assignment = db.get(DepartmentAssignment, aid2)
            assignment.state, assignment.attempts = 'failed', assignment.max_attempts
            db.commit()
        assert client.post(f'/assignments/{aid2}/actions', json={'action': 'retry'}).status_code == 409
        with SessionLocal() as db:
            assignment = db.get(DepartmentAssignment, aid2)
            assignment.attempts = 1
            db.get(ResearchRun, rid2).tokens = agent_loop.MAX_TOKENS
            db.commit()
        assert client.post(f'/assignments/{aid2}/actions', json={'action': 'retry'}).status_code == 409
        release_pause()
        coordination.run_worker()


def test_demo_separation_planned_roles_and_qa_permissions():
    with TestClient(app) as client:
        cid, rid, _ = paused_case(client)
        with SessionLocal() as db:
            with pytest.raises(HTTPException):
                coordination.enqueue(db, db.get(Candidate, cid), db.get(ResearchRun, rid), 'business_development')
            with pytest.raises(HTTPException):
                coordination.enqueue(db, db.get(Candidate, cid), db.get(ResearchRun, rid), 'quality_assurance')
        with SessionLocal() as db:
            db.add(DepartmentAssignment(
                department_id='business_development', scope='business', business_key='synthetic-topic',
                candidate_id=cid, mode='demo', objective='Synthetic business scope must not contain candidate references.',
                budget=json.dumps(coordination.BUDGET), next_action='Not dispatchable.',
            ))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
        release_pause()
        assert coordination.claim_next('live') is None
        claim = coordination.claim_next('demo')
        coordination.execute_claim(*claim)
        qa_claim = coordination.claim_next('demo')
        with assignment_scope(*qa_claim):
            with pytest.raises(ValueError, match='permission'):
                ResearchTools(rid, PROFILE).execute('fetch_page', {'url': 'https://www.daad.de/en/'})
            with pytest.raises(ValueError, match='permitted'):
                ResearchTools(rid, PROFILE).read_evidence(987654321)
        coordination.execute_claim(*qa_claim)
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'needs_review'
        assert detail['research']['evidence'] == []
        assert detail['research']['approved_ids'] == []


def test_coordination_migration_is_reversible_and_preserves_assessment_history():
    isolated = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(isolated)
    upgrade_case_inbox(isolated)
    upgrade_candidate_memory(isolated)
    upgrade_department_coordination(isolated)
    upgrade_department_coordination(isolated)
    with isolated.begin() as connection:
        connection.execute(text(
            "INSERT INTO candidates (id,name,raw_cv_text,language_level,current_status,mode,profile_version) "
            "VALUES (1,'Synthetic','Synthetic degree','B1','completed','demo',1)"
        ))
        connection.execute(text(
            "INSERT INTO research_runs (id,candidate_id,version,profile_version,status,is_outdated,stage,steps,tokens,elapsed_seconds,approved_ids) "
            """VALUES (1,1,1,1,'completed',0,'done',2,3,4,'["historical-option"]')"""
        ))
    downgrade_department_coordination(isolated)
    with isolated.connect() as connection:
        assert connection.execute(text('SELECT approved_ids FROM research_runs')).scalar_one() == '["historical-option"]'
        assert connection.execute(text('SELECT name FROM candidates')).scalar_one() == 'Synthetic'
        assert connection.execute(text('SELECT id FROM schema_migrations WHERE id=:id'),
                                  {'id': DEPARTMENT_COORDINATION_MIGRATION}).first() is None
    upgrade_department_coordination(isolated)
    isolated.dispose()

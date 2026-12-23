import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import httpx
from openai import APITimeoutError, OpenAI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from backend import agent_loop, agents, model_gateway, research_tools
from backend.app import app
from backend.database import Base, SessionLocal, engine
from backend.assignment_scope import assignment_scope, lease_deadline
from backend.migrations import (
    MODEL_GATEWAY_MIGRATION, downgrade_model_gateway, upgrade_case_inbox,
    UNIVERSITY_PROGRAMME_GATEWAY_MIGRATION, downgrade_university_programme_gateway,
    upgrade_department_coordination, upgrade_model_gateway, upgrade_routing_spending,
    upgrade_university_programme_gateway,
)
from backend.models import (
    AgentCheckpoint, Candidate, DepartmentAssignment, DispatchControl,
    ModelRoutePin, ResearchRun, ToolExecution,
)
from backend.schemas import RoutePlan, UniversityProgrammeResearchProposal

PROFILE = {
    'name': 'Gateway Synthetic',
    'raw_cv_text': 'BSc computer science. Interested in postgraduate study in Germany.',
    'language_level': 'B1',
}
QUOTE = 'Applicants must provide evidence of their qualification for assessment.'
PLAN = {
    'scores': dict(direct_work_score=10, masters_placement_score=70, bachelors_placement_score=0,
                   ausbildung_placement_score=0, strategic_monetization_flag='Synthetic only'),
    'recommendations': [dict(track='masters', rationale='Explicit study goal supports research.',
                             priority='primary', prerequisites_to_check=['Verify transcript'])],
    'combination_strategy': 'Research the degree route conditionally.',
    'missing_profile_information': [],
}
DOSSIER = {
    'motivation_letter': 'Synthetic motivation draft. Verify all facts and complete missing details.',
    'cover_letter': 'Synthetic cover draft. Verify all facts and complete missing details.',
    'email_draft': 'Synthetic enquiry draft. Do not send without review.',
}


def reply(name, arguments, call_id='synthetic-call'):
    message = {'role': 'assistant', 'tool_calls': [
        {'id': call_id, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(arguments)}}]}
    return SimpleNamespace(usage=SimpleNamespace(total_tokens=100), choices=[
        SimpleNamespace(message=SimpleNamespace(model_dump=lambda **_: message))])


def fake_client(handler):
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(side_effect=handler))))


def install_fake(monkeypatch, provider):
    def adapter(client=None, timeout=45):
        return model_gateway.OpenAIAdapter(provider if client is None else client, timeout)
    monkeypatch.setattr(agent_loop, 'open_adapter', adapter)
    monkeypatch.setattr(agents, 'open_adapter', adapter)


def test_gateway_workflow_and_approved_drafting(monkeypatch):
    monkeypatch.setenv('AGENT_MODE', 'live')
    stages = []

    def respond(**kwargs):
        assert kwargs['model'] == 'gpt-4o' and kwargs['parallel_tool_calls'] is False
        finish = next(t for t in kwargs['tools'] if t['function']['name'] == 'finish_stage')
        stage = finish['function']['parameters']['title']
        messages = kwargs['messages']
        stages.append(stage)
        if stage == 'IntakeAnalysis':
            return reply('finish_stage', {
                'interests': [dict(track='masters', document_ref='cv', source_quote=PROFILE['raw_cv_text'])],
                'conflicts': [], 'questions': [], 'limitations': ['Synthetic provider only.'],
            }, 'intake-finish')
        if stage == 'RoutePlan':
            return reply('finish_stage', PLAN, 'plan-finish')
        if stage == 'UniversityProgrammeResearchProposal':
            tool_messages = [m for m in messages if m['role'] == 'tool']
            if not tool_messages:
                return reply('fetch_page', {'url': 'https://www.daad.de/en/'}, 'fetch')
            document = json.loads(tool_messages[0]['content'])
            if len(tool_messages) == 1:
                return reply('save_evidence', {'document_id': document['document_id'], 'claim': QUOTE,
                                               'excerpt': QUOTE}, 'evidence')
            evidence = json.loads(tool_messages[1]['content'])['evidence_id']
            return reply('finish_stage', {'options': [{
                'id': 'degree', 'track': 'masters', 'title': 'Synthetic degree',
                'institution_or_authority': 'Synthetic institution',
                'rationale': 'Research conditionally; this is not eligibility.',
                'requirements': [{'claim': QUOTE, 'evidence_ids': [evidence],
                                  'candidate_fact': 'BSc computer science.', 'assessment': 'potential_match'}],
                'next_steps': ['Verify transcript'], 'unresolved_questions': ['Credits remain unknown'],
                'programme': {
                    'institution': {'value': 'Synthetic institution', 'evidence_ids': [evidence]},
                    'degree': {'value': 'Master of Science', 'evidence_ids': [evidence]},
                    'intake': {'value': 'Winter 2027', 'evidence_ids': [evidence]},
                    'application_channel': {'value': 'Institution portal', 'evidence_ids': [evidence]},
                    'subject_requirements': [], 'credit_requirements': [],
                    'credit_equivalence': {'value': None, 'evidence_ids': []},
                    'language_requirements': [], 'fees': [],
                    'deadlines': [{'value': '31 May 2027', 'evidence_ids': [evidence]}],
                    'candidate_evidence': ['BSc computer science.'],
                    'gaps': [], 'next_action': 'Confirm the official programme details.',
                },
            }], 'unavailable_tracks': [], 'unavailable_reasons': [],
                'limitations': ['Synthetic source.']}, 'research-finish')
        if stage == 'VerificationReport':
            request = json.loads(messages[-1]['content'])
            proposal = request['proposal']
            reviews = [{
                'option_id': option['id'], 'requirement_index': index,
                'verdict': 'supported', 'reason': 'Synthetic QA verified the source excerpt.',
            } for option in proposal['options'] for index, _ in enumerate(option['requirements'])]
            return reply('finish_stage', {'reviews': reviews, 'limitations': ['Eligibility remains undetermined.']}, 'verify-finish')
        assert stage == 'Dossier'
        return reply('finish_stage', DOSSIER, 'draft-finish')

    provider = fake_client(respond)
    install_fake(monkeypatch, provider)
    monkeypatch.setattr(research_tools.ResearchTools, 'fetch_page', lambda self, url:
                        self.store_document(url, 'Synthetic source', QUOTE, [], 'http'))
    with TestClient(app) as client:
        created = client.post('/candidates/triage', json=PROFILE).json()
        cid, rid = created['candidate_id'], created['assessment_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'awaiting_approval'
        assert detail['research']['approved_ids'] == [] and detail['dossiers'] == []
        assert stages == ['IntakeAnalysis', 'RoutePlan', 'UniversityProgrammeResearchProposal',
                          'UniversityProgrammeResearchProposal', 'UniversityProgrammeResearchProposal',
                          'VerificationReport']
        with SessionLocal() as db:
            pins = {p.operation: p for p in db.scalars(select(ModelRoutePin).where(ModelRoutePin.assessment_id == rid))}
            assert pins['intake'].department == pins['chief_plan'].department == 'candidate_intelligence'
            assert pins['chief_plan'].assignment_id == pins['intake'].assignment_id
            assert pins['university_programme_research'].department == 'university_placement'
            assert pins['verify'].department == 'quality_assurance'
            assert all(p.provider == 'openai' and p.model == 'gpt-4o' for p in pins.values())
        approved = client.post(f'/candidates/{cid}/research/approve', json={
            'option_ids': ['degree'], 'acknowledge_uncertainty': True, 'review_note': 'Synthetic director review.',
        })
        assert approved.status_code == 202
        assert len(client.get(f'/candidates/{cid}').json()['dossiers']) == 3
        with SessionLocal() as db:
            pin = db.scalar(select(ModelRoutePin).where(ModelRoutePin.assessment_id == rid,
                                                        ModelRoutePin.operation == 'draft'))
            assert pin.department is None and pin.assignment_id is None and pin.profile_version == 1


def test_legacy_forced_calls_and_demo_never_contacts_provider(monkeypatch):
    def respond(**kwargs):
        name = kwargs['tool_choice']['function']['name']
        if name == 'generate_four_way_opportunity_score':
            return reply(name, PLAN['scores'], 'legacy-score')
        if name == 'propose_ten_university_matches':
            return reply(name, {'matches': [{
                'institution_name': institution, 'program_name': 'Synthetic research',
                'tuition_fee_structure': 'Not verified',
                'matching_rationale': 'Director must verify requirements.',
                'source_url': url,
            } for institution, url in agents.CATALOG]}, 'legacy-matches')
        assert name == 'create_application_drafts'
        return reply(name, DOSSIER, 'legacy-draft')

    provider = fake_client(respond)
    install_fake(monkeypatch, provider)
    monkeypatch.setenv('AGENT_MODE', 'demo')
    with TestClient(app) as client:
        client.post('/candidates/triage', json={**PROFILE, 'workflow': 'legacy'})
        client.post('/candidates/triage', json=PROFILE)
        provider.chat.completions.create.assert_not_called()
        monkeypatch.setenv('AGENT_MODE', 'live')
        cid = client.post('/candidates/triage', json={**PROFILE, 'workflow': 'legacy'}).json()['candidate_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'awaiting_approval'
        assert provider.chat.completions.create.call_count == 2 and not detail['dossiers']
        assert client.post(f'/candidates/{cid}/approve', json={
            'approved_ids': [item['id'] for item in detail['matches']],
        }).status_code == 202
        assert len(client.get(f'/candidates/{cid}').json()['dossiers']) == 3
        assert provider.chat.completions.create.call_count == 3


def new_run():
    with SessionLocal() as db:
        candidate = Candidate(**PROFILE, mode='live')
        db.add(candidate)
        db.flush()
        run = ResearchRun(candidate_id=candidate.id, mode='live')
        db.add(run)
        db.commit()
        return run.id


def new_university_assignment():
    with SessionLocal() as db:
        candidate = Candidate(**PROFILE, mode='live')
        db.add(candidate)
        db.flush()
        run = ResearchRun(candidate_id=candidate.id, mode='live')
        db.add(run)
        db.flush()
        candidate.active_run_id = run.id
        from backend.coordination import enqueue
        assignment = enqueue(db, candidate, run)
        token = 'synthetic-university-lease'
        timestamp = lease_deadline()
        assignment.state = 'running'
        assignment.lease_token = token
        assignment.lease_until = timestamp
        control = db.get(DispatchControl, 1)
        control.paused = False
        control.lease_token, control.lease_until = token, timestamp
        db.commit()
        return candidate.id, run.id, assignment.id, token


def university_payload():
    return {
        'profile': {'authorized_facts': {}},
        'orchestrator_plan': {'recommendations': [{'track': 'masters'}]},
        'remaining_option_limit': 10,
        'official_domains': ['daad.de'],
    }


def finish_university():
    return reply('finish_stage', {
        'options': [], 'unavailable_tracks': ['masters'],
        'unavailable_reasons': [{
            'track': 'masters', 'reason': 'Synthetic failure-recovery test has no programme source.',
        }],
        'limitations': ['Synthetic provider failure recovery test.'],
    }, 'university-finish')


def test_pinned_resume_privacy_route_change_and_rollback_switch(monkeypatch):
    Base.metadata.create_all(engine)
    rid = new_run()
    model = fake_client([reply('request_human_review', {'question': 'Confirm the transcript?'}, 'receipt'),
                         RuntimeError('interrupted')])
    tools = Mock()
    tools.execute.return_value = {'requires_human_review': True}
    with pytest.raises(RuntimeError, match='interrupted'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, tools, ('request_human_review',), model)
    with SessionLocal() as db:
        cp = db.scalar(select(AgentCheckpoint).where(AgentCheckpoint.run_id == rid))
        cp.messages = json.dumps(json.loads(cp.messages)[:-1])
        steps = db.get(ResearchRun, rid).steps
        assert db.get(ModelRoutePin, cp.id).operation == 'chief_plan'
        db.commit()
    model.chat.completions.create.reset_mock(side_effect=True)
    model.chat.completions.create.return_value = reply('finish_stage', PLAN, 'final')
    tools.execute.reset_mock()
    with pytest.raises(model_gateway.GatewayError, match='tool permissions changed'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, tools, (), model)
    monkeypatch.setenv('MODEL_GATEWAY_CLOUD_ACCESS', 'blocked')
    with pytest.raises(model_gateway.GatewayError, match='blocked'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, tools, ('request_human_review',), model)
    monkeypatch.setenv('MODEL_GATEWAY_CLOUD_ACCESS', 'allowed')
    monkeypatch.setenv('OPENAI_BASE_URL', 'https://different.example/v1')
    with pytest.raises(model_gateway.GatewayError, match='pinned model route'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, tools, ('request_human_review',), model)
    model.chat.completions.create.assert_not_called()
    tools.execute.assert_not_called()
    monkeypatch.delenv('OPENAI_BASE_URL')
    monkeypatch.setenv('MODEL_GATEWAY_ADAPTER', 'compatibility')
    assert agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, tools, ('request_human_review',), model)
    tools.execute.assert_not_called()
    with SessionLocal() as db:
        assert db.get(ResearchRun, rid).steps == steps + 1
        assert len(list(db.scalars(select(ToolExecution).where(ToolExecution.run_id == rid)))) == 1


def test_invalid_response_unsupported_request_and_health(monkeypatch):
    route = model_gateway.compatibility_route()
    context = model_gateway.ModelContext('test', None, None, None, None, None, 'live')
    request = model_gateway.ModelRequest(context, route, [], [], model_gateway.ToolChoice('required'))
    model = fake_client([SimpleNamespace(choices=[], usage=None)])
    with model_gateway.open_adapter(model) as adapter:
        with pytest.raises(model_gateway.GatewayError, match='distinct named tools'):
            adapter.complete(request)
        model.chat.completions.create.assert_not_called()
        tools = [model_gateway.ModelTool('finish_stage', 'Finish', {})]
        with pytest.raises(model_gateway.GatewayError, match='invalid single'):
            adapter.complete(model_gateway.ModelRequest(context, route, [], tools, model_gateway.ToolChoice('required')))
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    with TestClient(app) as client:
        assert client.get('/health').json()['model_readiness'] == 'demo'
        monkeypatch.setenv('AGENT_MODE', 'live')
        assert client.get('/health').json()['model_readiness'] == 'missing_credentials'
        monkeypatch.setenv('MODEL_GATEWAY_CLOUD_ACCESS', 'blocked')
        assert client.get('/health').json()['model_readiness'] == 'blocked'


def test_timeout_and_legacy_binding_are_safe(monkeypatch):
    Base.metadata.create_all(engine)
    rid = new_run()
    model = fake_client([APITimeoutError(request=httpx.Request('POST', 'https://example.test/'))])
    with pytest.raises(model_gateway.GatewayError) as failure:
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, Mock(), (), model)
    assert failure.value.code == 'transport' and 'example.test' not in str(failure.value)
    with SessionLocal() as db:
        run = db.get(ResearchRun, rid)
        assert run.steps == 1 and run.tokens > 0
        checkpoint = db.scalar(select(AgentCheckpoint).where(AgentCheckpoint.run_id == rid))
        db.delete(db.get(ModelRoutePin, checkpoint.id))
        db.commit()
    model.chat.completions.create.reset_mock(side_effect=True)
    model.chat.completions.create.return_value = reply('finish_stage', PLAN)
    monkeypatch.delenv('MODEL_BIND_LEGACY_DEFAULT', raising=False)
    with pytest.raises(model_gateway.GatewayError, match='original checkpoint endpoint is unknown'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, Mock(), (), model)
    model.chat.completions.create.assert_not_called()
    monkeypatch.setenv('MODEL_BIND_LEGACY_DEFAULT', '1')
    assert agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, Mock(), (), model)
    with SessionLocal() as db:
        assert db.get(ResearchRun, rid).steps == 2


def test_pinned_checkpoint_rejects_changed_profile(monkeypatch):
    Base.metadata.create_all(engine)
    rid = new_run()
    model = fake_client([RuntimeError('interrupted')])
    with pytest.raises(RuntimeError, match='interrupted'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, Mock(), (), model)
    with SessionLocal() as db:
        db.get(ResearchRun, rid).profile_version = 2
        db.commit()
    model.chat.completions.create.reset_mock(side_effect=True)
    with pytest.raises(RuntimeError, match='stale'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, Mock(), (), model)
    model.chat.completions.create.assert_not_called()


def test_university_operation_authorization_denial_and_same_route_recovery(monkeypatch):
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'cloud_authorized')
    monkeypatch.delenv('OPENAI_BASE_URL', raising=False)
    with TestClient(app):
        _, rid, assignment_id, token = new_university_assignment()
        model = fake_client([
            RuntimeError('synthetic provider interruption'),
            finish_university(),
        ])
        tools = Mock()
        with assignment_scope(assignment_id, token):
            with pytest.raises(RuntimeError, match='synthetic provider interruption'):
                agent_loop.run_loop(
                    rid, 'university_programmes', 'Synthetic academic task',
                    {**university_payload(), '_gateway_operation': 'university_programme_research'},
                    UniversityProgrammeResearchProposal, tools,
                    ('search_web', 'fetch_page', 'browse_page', 'extract_document',
                     'save_evidence', 'read_evidence', 'compare_requirements',
                     'request_human_review'), model,
                )
            result = agent_loop.run_loop(
                rid, 'university_programmes', 'Synthetic academic task',
                {**university_payload(), '_gateway_operation': 'university_programme_research'},
                UniversityProgrammeResearchProposal, tools,
                ('search_web', 'fetch_page', 'browse_page', 'extract_document',
                 'save_evidence', 'read_evidence', 'compare_requirements',
                 'request_human_review'), model,
            )
        assert result.unavailable_tracks == ['masters']
        assert model.chat.completions.create.call_count == 2
        assert all(call.kwargs['model'] == 'gpt-4o'
                   for call in model.chat.completions.create.call_args_list)
        with SessionLocal() as db:
            checkpoint = db.scalar(select(AgentCheckpoint).where(
                AgentCheckpoint.run_id == rid, AgentCheckpoint.stage == 'university_programmes'))
            pin = db.get(ModelRoutePin, checkpoint.id)
            assert pin.operation == 'university_programme_research'
            assert pin.department == 'university_placement'
            assert checkpoint.result
            db.get(DepartmentAssignment, assignment_id).state = 'completed'
            control = db.get(DispatchControl, 1)
            control.lease_token = control.lease_until = None
            db.commit()

        _, denied_run, denied_assignment, denied_token = new_university_assignment()
        monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'local_only')
        denied_model = fake_client([])
        with assignment_scope(denied_assignment, denied_token):
            with pytest.raises(model_gateway.GatewayError, match='No authorized'):
                agent_loop.run_loop(
                    denied_run, 'university_programmes', 'Synthetic academic task',
                    {**university_payload(), '_gateway_operation': 'university_programme_research'},
                    UniversityProgrammeResearchProposal, Mock(),
                    ('search_web', 'fetch_page', 'browse_page', 'extract_document',
                     'save_evidence', 'read_evidence', 'compare_requirements',
                     'request_human_review'), denied_model,
                )
        denied_model.chat.completions.create.assert_not_called()
        with SessionLocal() as db:
            db.get(DepartmentAssignment, denied_assignment).state = 'completed'
            control = db.get(DispatchControl, 1)
            control.lease_token = control.lease_until = None
            db.commit()
        monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'cloud_authorized')


def test_unavailable_academic_track_requires_an_explanation():
    with pytest.raises(ValueError, match='exactly one explanation'):
        UniversityProgrammeResearchProposal.model_validate({
            'options': [], 'unavailable_tracks': ['bachelors'],
            'unavailable_reasons': [], 'limitations': [],
        })


def test_reused_tool_id_cannot_replay_an_unrelated_receipt():
    Base.metadata.create_all(engine)
    rid = new_run()
    model = fake_client([
        reply('request_human_review', {'question': 'First question?'}, 'reused'),
        reply('request_human_review', {'question': 'Different question?'}, 'reused'),
    ])
    tools = Mock()
    tools.execute.return_value = {'requires_human_review': True}
    with pytest.raises(RuntimeError, match='tool call ID was reused'):
        agent_loop.run_loop(rid, 'plan', 'Plan', {}, RoutePlan, tools, ('request_human_review',), model)
    assert tools.execute.call_count == 1


def test_model_transport_never_follows_redirects():
    seen = []

    def redirect(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={'location': 'https://other.example/collect'})

    with OpenAI(api_key='synthetic-key', base_url='https://synthetic.example/v1', max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(redirect),
                                         follow_redirects=False)) as client:
        with pytest.raises(model_gateway.GatewayError, match='provider request failed'):
            agents.function_call('Synthetic', 'Return the test plan', {}, RoutePlan, 'plan', client=client)
    assert len(seen) == 1 and seen[0].startswith('https://synthetic.example/')

    with OpenAI(api_key='synthetic-key', base_url='https://synthetic.example/v1', max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(redirect),
                                         follow_redirects=True)) as client:
        with pytest.raises(model_gateway.GatewayError, match='disable HTTP redirects'):
            agents.function_call('Synthetic', 'Return the test plan', {}, RoutePlan, 'plan', client=client)
    assert len(seen) == 1


def test_additive_migration_and_rollback():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    upgrade_case_inbox(engine)
    upgrade_department_coordination(engine)
    with engine.begin() as connection:
        ModelRoutePin.__table__.drop(connection)
        connection.execute(text("INSERT INTO candidates (id,name,raw_cv_text,language_level,current_status,mode,profile_version) "
                                "VALUES (77,'Synthetic','Synthetic','B1','queued','demo',1)"))
    upgrade_model_gateway(engine)
    upgrade_model_gateway(engine)
    with engine.begin() as connection:
        assert connection.execute(text('SELECT count(*) FROM schema_migrations WHERE id=:id'),
                                  {'id': MODEL_GATEWAY_MIGRATION}).scalar_one() == 1
        assert connection.execute(text('SELECT count(*) FROM candidates WHERE id=77')).scalar_one() == 1
    downgrade_model_gateway(engine)
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM candidates WHERE id=77')).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM sqlite_master WHERE name='model_route_pins'")).scalar_one() == 0
    engine.dispose()


def test_university_operation_policy_migration_and_safe_rollback():
    test_engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(test_engine)
    upgrade_routing_spending(test_engine)
    upgrade_model_gateway(test_engine)
    upgrade_university_programme_gateway(test_engine)
    with test_engine.connect() as connection:
        row = connection.execute(text(
            "SELECT enabled, active, capabilities, protocol FROM model_routing_policies "
            "WHERE operation='university_programme_research' "
            "AND department='university_placement'"
        )).one()
        assert row.enabled and row.active
        assert json.loads(row.capabilities) == ['tool_calls', 'structured_output', 'external_tools']
        assert row.protocol == 'openai-chat-completions'
        assert connection.execute(text(
            'SELECT count(*) FROM schema_migrations WHERE id=:id'
        ), {'id': UNIVERSITY_PROGRAMME_GATEWAY_MIGRATION}).scalar_one() == 1
    downgrade_university_programme_gateway(test_engine)
    with test_engine.connect() as connection:
        assert connection.execute(text(
            "SELECT count(*) FROM model_routing_policies WHERE operation='university_programme_research'"
        )).scalar_one() == 0
        assert connection.execute(text(
            'SELECT count(*) FROM schema_migrations WHERE id=:id'
        ), {'id': UNIVERSITY_PROGRAMME_GATEWAY_MIGRATION}).scalar_one() == 0
    test_engine.dispose()

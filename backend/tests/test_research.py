import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from backend.app import app
from backend.database import SessionLocal, Base, engine
from backend.models import Candidate, ResearchRun, SourceDocument, AgentCheckpoint, ToolExecution
from backend.schemas import IntakeAnalysis, RoutePlan, ResearchProposal, VerificationReport, Dossier
from backend.research_tools import ResearchTools, source_url
from backend import research_workflow as workflow, agent_loop, research_tools

PROFILE = {'name': 'Synthetic Example', 'raw_cv_text': 'BSc computer science. Three years software experience. Interested in study or skilled work.', 'language_level': 'B1'}
QUOTE = 'Applicants must provide evidence of their qualification for assessment.'


@pytest.fixture(autouse=True)
def tables():
    Base.metadata.create_all(engine)


def create_run(mode='live'):
    with SessionLocal() as db:
        candidate = Candidate(**PROFILE, mode=mode)
        db.add(candidate)
        db.flush()
        run = ResearchRun(candidate_id=candidate.id)
        db.add(run)
        db.commit()
        return candidate.id, run.id


def plan_data():
    return RoutePlan.model_validate({
        'scores': dict(direct_work_score=60, masters_placement_score=70, bachelors_placement_score=40,
            ausbildung_placement_score=55, strategic_monetization_flag='Synthetic assessment only'),
        'recommendations': [dict(track=t, rationale='Research this route against the supplied profile.', priority='primary' if i == 0 else 'alternative', prerequisites_to_check=['Verify qualifications']) for i, t in enumerate(['masters', 'ausbildung', 'opportunity_card', 'blue_card'])],
        'combination_strategy': 'Compare training and degree options with conditional migration alternatives.',
        'missing_profile_information': ['Recognition and funding']})


def mock_stages(monkeypatch, verdict='supported', fail_once=False):
    calls = []
    def run(rid, stage, instruction, payload, schema, tools, allowed):
        calls.append((stage, payload))
        if stage == 'intake':
            return IntakeAnalysis(
                interests=[dict(track=r.track, document_ref='cv', source_quote=payload['cv']) for r in plan_data().recommendations],
                conflicts=[], questions=[], limitations=['Synthetic stage fixture, not route advice.'])
        if stage == 'plan':
            return plan_data()
        if stage == 'research':
            assert payload['orchestrator_plan']['recommendations'][1]['track'] == 'ausbildung'
            document = tools.store_document('https://www.make-it-in-germany.com/en/', 'Synthetic official document', QUOTE, [], 'http')
            eid = tools.save_evidence(document['document_id'], QUOTE, QUOTE)['evidence_id']
            return ResearchProposal.model_validate({'options': [dict(id=t, track=t, title=t + ' research option', institution_or_authority='Synthetic authority', rationale='Illustrative option for testing route handoff.', requirements=[dict(claim=QUOTE, evidence_ids=[eid], candidate_fact='BSc computer science.', assessment='potential_match')], next_steps=['Verify all remaining requirements'], unresolved_questions=['Recognition is unconfirmed']) for t in ['masters', 'ausbildung', 'opportunity_card', 'blue_card']], 'unavailable_tracks': [], 'limitations': ['Synthetic source, tests only']})
        if stage == 'verify':
            return VerificationReport(reviews=[dict(option_id=t, requirement_index=0, verdict=verdict, reason='Synthetic verification result') for t in ['masters', 'ausbildung', 'opportunity_card', 'blue_card']], limitations=['Candidate eligibility undetermined'])
        assert stage == 'draft'
        assert {o['track'] for o in payload['approved_options']} == {'ausbildung', 'opportunity_card'}
        return Dossier(motivation_letter='Synthetic training preparation note. Verify all candidate facts before use.', cover_letter='Synthetic training cover letter. No eligibility or offer is confirmed.', email_draft='Synthetic enquiry about training and migration requirements.')
    monkeypatch.setattr(workflow, 'run_loop', run)
    monkeypatch.setenv('AGENT_MODE', 'live')
    return calls


def test_mixed_route_handoff_and_human_gate(monkeypatch):
    calls = mock_stages(monkeypatch)
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'awaiting_approval'
        assert len(detail['research']['proposal']['options']) == 4
        assert detail['matches'] == []
        assert detail['dossiers'] == []
        assert client.post(f'/candidates/{cid}/approve', json={'approved_ids': [1]*10}).status_code == 409
        approval = dict(option_ids=['ausbildung', 'opportunity_card'], acknowledge_uncertainty=True, review_note='Reviewed requirements; recognition remains pending.')
        assert client.post(f'/candidates/{cid}/research/approve', json={**approval, 'acknowledge_uncertainty': False}).status_code == 422
        assert client.post(f'/candidates/{cid}/research/approve', json={**approval, 'option_ids': ['alien']}).status_code == 422
        assert client.post(f'/candidates/{cid}/research/approve', json={**approval, 'option_ids': ['ausbildung']*2}).status_code == 422
        assert client.post(f'/candidates/{cid}/research/approve', json=approval).status_code == 202
        assert client.post(f'/candidates/{cid}/research/approve', json=approval).status_code == 409
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'completed'
        assert len(detail['dossiers']) == 3
        assert [c[0] for c in calls] == ['intake', 'plan', 'research', 'verify', 'draft']
        assert client.get(f'/candidates/{cid}/export/pdf').content.startswith(b'%PDF')


def test_unsupported_claims_block_approval(monkeypatch):
    mock_stages(monkeypatch, verdict='contradictory')
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'needs_review'
        assert detail['research']['verification']['eligible_option_ids'] == []
        assert client.post(f'/candidates/{cid}/research/approve', json=dict(option_ids=['masters'], acknowledge_uncertainty=True, review_note='Cannot bypass verification')).status_code == 409


def test_stale_evidence_blocked_at_approval(monkeypatch):
    mock_stages(monkeypatch)
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        with SessionLocal() as db:
            rid = workflow.get_run(db, cid).id
            doc = db.scalar(select(SourceDocument).where(SourceDocument.run_id == rid))
            doc.retrieved_at = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
            db.commit()
        assert client.post(f'/candidates/{cid}/research/approve', json=dict(option_ids=['masters'], acknowledge_uncertainty=True, review_note='Stale sources cannot pass')).status_code == 422


def test_demo_is_honest_and_refreshable():
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'needs_review'
        assert detail['research']['evidence'] == []
        assert 'DEMO' in detail['research']['plan']['combination_strategy']
        assert client.post(f'/candidates/{cid}/retry').status_code == 409
        assert client.post(f'/candidates/{cid}/research/restart').status_code == 202
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'needs_review'


def test_missing_key_and_resume(monkeypatch):
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        assert 'OPENAI_API_KEY' in client.get(f'/candidates/{cid}').json()['error']
        assert client.post(f'/candidates/{cid}/retry').status_code == 202
        with SessionLocal() as db:
            run = workflow.get_run(db, cid)
            assert len(list(db.scalars(select(AgentCheckpoint).where(AgentCheckpoint.run_id == run.id)))) == 1


def test_evidence_isolation_and_exact_quotes():
    _, first = create_run()
    _, second = create_run()
    one = ResearchTools(first, {'cv': PROFILE['raw_cv_text']})
    two = ResearchTools(second, {'cv': PROFILE['raw_cv_text']})
    doc = one.store_document('https://www.daad.de/en/', 'Source', QUOTE, [], 'http')
    with pytest.raises(ValueError, match='verbatim'):
        one.save_evidence(doc['document_id'], QUOTE, 'Invented supporting excerpt')
    with pytest.raises(ValueError, match='belong'):
        two.save_evidence(doc['document_id'], QUOTE, QUOTE)
    eid = one.save_evidence(doc['document_id'], QUOTE, QUOTE)['evidence_id']
    assert one.save_evidence(doc['document_id'], QUOTE, QUOTE)['evidence_id'] == eid
    with pytest.raises(ValueError, match='belong'):
        two.read_evidence(eid)
    with pytest.raises(ValueError, match='exact CV'):
        one.compare_requirements(eid, 'Invented doctorate')


@pytest.mark.parametrize('url', ['http://www.daad.de', 'https://localhost', 'https://www.daad.de.evil.test', 'https://x@www.daad.de', 'https://www.daad.de:8443'])
def test_source_url_policy(url):
    with pytest.raises(ValueError):
        source_url(url, resolve=False)


def test_private_dns_and_search_identifiers(monkeypatch):
    monkeypatch.setattr(research_tools.socket, 'getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('127.0.0.1', 443))])
    with pytest.raises(ValueError, match='Private'):
        research_tools.download('https://www.daad.de/')
    _, rid = create_run()
    with pytest.raises(ValueError, match='identifiers'):
        ResearchTools(rid, {'name': 'Synthetic Example'}).search_web('Synthetic Example masters')


def test_downloader_pins_dns_and_blocks_redirect_escape(monkeypatch):
    import httpx
    original_client = httpx.Client
    requests = []
    def handle(request):
        requests.append(request)
        assert request.url.host == '93.184.216.34'
        assert request.headers['host'] == 'www.daad.de'
        assert request.extensions['sni_hostname'] == 'www.daad.de'
        return httpx.Response(302, headers={'location': 'https://localhost/secret'})
    monkeypatch.setattr(research_tools.socket, 'getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('93.184.216.34', 443))])
    monkeypatch.setattr(research_tools.httpx, 'Client', lambda **kw: original_client(transport=httpx.MockTransport(handle), **kw))
    with pytest.raises(ValueError, match='allowlist'):
        research_tools.download('https://www.daad.de/')
    assert len(requests) == 1


def test_html_and_pdf_extraction():
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas
    title, text, links = research_tools.extract_bytes(b'<html><title>Source</title><script>secret command</script><p>Official requirement text.</p><a href="/more">More</a></html>', 'text/html')
    assert title == 'Source' and 'secret command' not in text
    assert links[0]['url'] == '/more'
    stream = BytesIO()
    canvas = Canvas(stream)
    canvas.drawString(40, 750, QUOTE)
    canvas.save()
    assert QUOTE in research_tools.extract_bytes(stream.getvalue(), 'application/pdf')[1]
    with pytest.raises(ValueError, match='Unsupported'):
        research_tools.extract_bytes(b'unknown', 'application/octet-stream')


def response(name, args, call_id='call_1'):
    message = {'role': 'assistant', 'tool_calls': [{'id': call_id, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}]}
    return SimpleNamespace(usage=SimpleNamespace(total_tokens=100), choices=[SimpleNamespace(message=SimpleNamespace(model_dump=lambda **kw: message))])


def test_loop_durable_tool_receipts_and_resume():
    _, rid = create_run()
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(side_effect=[response('request_human_review', {'question': 'Please confirm qualifications'}), RuntimeError('interrupted')]))))
    toolbox = ResearchTools(rid, {'cv': PROFILE['raw_cv_text']})
    with pytest.raises(RuntimeError, match='interrupted'):
        agent_loop.run_loop(rid, 'plan', 'Plan routes', PROFILE, RoutePlan, toolbox, ('request_human_review',), client)
    with SessionLocal() as db:
        checkpoint = db.scalar(select(AgentCheckpoint).where(AgentCheckpoint.run_id == rid))
        messages = json.loads(checkpoint.messages)
        # Simulate crash between receipt commit and adding tool message.
        checkpoint.messages = json.dumps(messages[:-1])
        db.commit()
    toolbox.execute = Mock(side_effect=AssertionError('Tool must not execute twice'))
    client.chat.completions.create = Mock(return_value=response('finish_stage', plan_data().model_dump(), 'finish'))
    result = agent_loop.run_loop(rid, 'plan', 'Plan routes', PROFILE, RoutePlan, toolbox, ('request_human_review',), client)
    assert result.recommendations[1].track == 'ausbildung'
    toolbox.execute.assert_not_called()
    agent_loop.run_loop(rid, 'plan', 'Plan routes', PROFILE, RoutePlan, toolbox, ('request_human_review',), client)
    assert client.chat.completions.create.call_count == 1


def test_loop_rejects_unavailable_tools_and_invalid_final():
    _, rid = create_run()
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(side_effect=[response('approve', {}, 'bad'), response('finish_stage', {}, 'invalid'), response('finish_stage', plan_data().model_dump(), 'ok')]))))
    toolbox = Mock()
    agent_loop.run_loop(rid, 'plan', 'Plan routes', PROFILE, RoutePlan, toolbox, (), client)
    toolbox.execute.assert_not_called()
    with SessionLocal() as db:
        receipt = db.scalar(select(ToolExecution).where(ToolExecution.run_id == rid))
        assert 'unavailable' in receipt.result


def test_loop_budget_survives_retry():
    _, rid = create_run()
    with SessionLocal() as db:
        db.get(ResearchRun, rid).steps = agent_loop.MAX_STEPS
        db.commit()
    client = Mock()
    for _ in range(2):
        with pytest.raises(RuntimeError, match='budget exhausted'):
            agent_loop.run_loop(rid, 'plan', '', PROFILE, RoutePlan, Mock(), (), client)
    client.chat.completions.create.assert_not_called()


def test_route_coverage_and_verifier_completeness(monkeypatch):
    plan = plan_data()
    with pytest.raises(RuntimeError, match='every recommended track'):
        workflow.validate_routes(plan, ResearchProposal(options=[], unavailable_tracks=['masters'], limitations=[]))
    mock_stages(monkeypatch)
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        with SessionLocal() as db:
            run = workflow.get_run(db, cid)
            proposal = ResearchProposal.model_validate_json(run.proposals)
            with pytest.raises(RuntimeError, match='every requirement'):
                workflow.verify_mechanically(db, run, db.get(Candidate, cid), proposal, VerificationReport(reviews=[], limitations=[]))

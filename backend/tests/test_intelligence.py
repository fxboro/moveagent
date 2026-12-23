import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from backend import agent_loop, coordination, intelligence, research_workflow as workflow
from backend.app import app
from backend.assignment_scope import assignment_scope
from backend.database import Base, SessionLocal
from backend.migrations import (
    CANDIDATE_INTELLIGENCE_MIGRATION, downgrade_candidate_intelligence,
    upgrade_candidate_intelligence, upgrade_candidate_memory, upgrade_case_inbox,
    upgrade_department_coordination,
)
from backend.models import (
    Candidate, CandidateFact, DepartmentAssignment, DispatchControl, Evidence,
    FactProposal, IntakeBrief, IntakeRoute, ResearchRun, SourceDocument,
)
from backend.schemas import (
    IntakeAnalysis, ResearchProposal, RoutePlan, UniversityProgrammeResearchProposal,
    VerificationReport,
)

PROFILE = {
    'name': 'Intelligence Synthetic Graduate',
    'raw_cv_text': 'BSc computer science. Three years software experience. Interested in postgraduate study and employment in Germany. Offer not documented.',
    'language_level': 'B1',
}
QUOTE = 'Applicants must provide evidence of their qualification for assessment.'
CERT_A = 'Synthetic certificate: 180 subject credits, version A.'
CERT_B = 'Synthetic certificate: 210 subject credits, version B.'


def provider(calls, *, conflict=False, fail_chief=False, work_uses_certificate=False):
    def run(rid, stage, instruction, payload, schema, tools, allowed):
        calls.append((rid, stage, payload))
        if stage == 'intake':
            cv = tools.execute('read_case_document', {'document_ref': 'cv'})
            assert cv['verification_state'] == 'self_reported' and cv['untrusted_content']
            args = dict(category='education', label='Degree statement', value='BSc computer science.',
                        document_ref='cv', source_quote='BSc computer science.')
            if conflict and payload['authorized_facts']['verified_documents']:
                args['supersedes_fact_id'] = payload['authorized_facts']['verified_documents'][0]['id']
            first = tools.execute('propose_fact', args)
            assert tools.execute('propose_fact', args)['proposal_id'] == first['proposal_id']
            question = dict(
                category='offer_details',
                question='Is there a documented offer, or should the next work step be job discovery?',
                affected_tracks=['skilled_work'],
                decision_impact='Offer-dependent assessment waits for documentation; academic research proceeds independently.',
            )
            tools.execute('request_clarification', question)
            return IntakeAnalysis(interests=[
                dict(track=t, document_ref='cv', source_quote='Interested in postgraduate study and employment in Germany.')
                for t in ('masters', 'skilled_work')
            ], conflicts=[], questions=[question], limitations=['Synthetic local provider double; no paid calls.'])
        if stage == 'plan':
            assert payload['intake_brief']['sections']['offer_details'] == []
            if fail_chief and sum(s == 'plan' for _, s, _ in calls) == 1:
                raise RuntimeError('Synthetic interrupted Chief handoff')
            return RoutePlan.model_validate({
                'scores': dict(direct_work_score=40, masters_placement_score=60, bachelors_placement_score=0,
                               ausbildung_placement_score=0, strategic_monetization_flag='Synthetic conditional research only.'),
                'recommendations': [
                    dict(track='masters', priority='primary', rationale='Explicit postgraduate goal and reported degree justify academic research.',
                         prerequisites_to_check=['Verify transcript and programme requirements']),
                    dict(track='skilled_work', priority='complementary', rationale='Explicit work goal and reported experience justify job discovery, not offer assessment.',
                         prerequisites_to_check=['Offer remains unknown; distinguish discovery from offer-dependent assessment']),
                ],
                'combination_strategy': 'Research academic requirements now and work discovery independently; no offer-dependent conclusion without documentation.',
                'missing_profile_information': ['An undocumented offer does not block academic research'],
            })
        if stage == 'university_programmes':
            doc = tools.store_document('https://www.daad.de/en/study/programmes/', 'Synthetic programme requirement', QUOTE, [], 'http')
            eid = tools.save_evidence(doc['document_id'], QUOTE, QUOTE)['evidence_id']
            return UniversityProgrammeResearchProposal.model_validate({
                'options': [{
                    'id': 'masters-synthetic', 'track': 'masters', 'title': 'masters independent research',
                    'institution_or_authority': 'Synthetic institution',
                    'rationale': 'Source-supported programme research, not an admission or eligibility decision.',
                    'requirements': [{
                        'claim': QUOTE, 'evidence_ids': [eid], 'candidate_fact': 'BSc computer science.',
                        'assessment': 'potential_match',
                    }],
                    'next_steps': ['Director must verify all remaining conditions'],
                    'unresolved_questions': ['Recognition remains unresolved.'],
                    'programme': {
                        'institution': {'value': 'Synthetic institution', 'evidence_ids': [eid]},
                        'degree': {'value': 'Master of Science', 'evidence_ids': [eid]},
                        'intake': {'value': 'Winter 2027', 'evidence_ids': [eid]},
                        'application_channel': {'value': 'University portal', 'evidence_ids': [eid]},
                        'subject_requirements': [], 'credit_requirements': [],
                        'credit_equivalence': {'value': None, 'evidence_ids': []},
                        'language_requirements': [], 'fees': [], 'deadlines': [],
                        'candidate_evidence': ['BSc computer science.'],
                        'gaps': ['Recognition requires an institutional decision.'],
                        'next_action': 'Request an institutional recognition review.',
                    },
                }],
                'unavailable_tracks': [], 'unavailable_reasons': [],
                'limitations': ['Synthetic source double only.'],
            })
        if stage == 'research':
            requested = [r['track'] for r in payload['orchestrator_plan']['recommendations']]
            doc = tools.store_document('https://www.daad.de/en/', 'Synthetic qualification requirement', QUOTE, [], 'http')
            eid = tools.save_evidence(doc['document_id'], QUOTE, QUOTE)['evidence_id']
            credits = [f for f in payload['profile']['authorized_facts']['verified_documents'] if f['category'] == 'subject_credits']
            return ResearchProposal.model_validate({
                'options': [
                    dict(id=f'{track}-synthetic', track=track, title=f'{track} independent research',
                         institution_or_authority='Synthetic institution',
                         rationale='Source-supported research, not a confirmed admission, offer or eligibility decision.',
                         requirements=[dict(claim=QUOTE, evidence_ids=[eid],
                                            candidate_fact=(credits[0]['source_quote'] if (track == 'masters' or work_uses_certificate) and credits else 'BSc computer science.'),
                                            assessment='potential_match')],
                         next_steps=['Director must verify all remaining conditions'], unresolved_questions=[])
                    for track in requested],
                'unavailable_tracks': [], 'limitations': ['Synthetic source double only.'],
            })
        assert stage == 'verify'
        return VerificationReport(
            reviews=[
                dict(option_id=o['id'], requirement_index=index, verdict='supported', reason='Exact synthetic source support.')
                for o in payload['proposal']['options']
                for index, _ in enumerate(o['requirements'])
            ],
            limitations=['No final candidate eligibility or offer is established.'],
        )
    return run


def test_graduate_academic_research_proceeds_with_unknown_offer_and_director_proposals(monkeypatch):
    calls = []
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setattr(workflow, 'run_loop', provider(calls))
    with TestClient(app) as client:
        created = client.post('/candidates/triage', json=PROFILE).json()
        cid, rid = created['candidate_id'], created['assessment_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'awaiting_approval'
        assert detail['dossiers'] == [] and detail['research']['approved_ids'] == []
        intake = client.get(f'/candidates/{cid}/intelligence').json()
        assert set(intake['brief']['sections']) == set(intelligence.ALL_CATEGORIES)
        assert intake['brief']['sections']['offer_details'] == []
        assert len(intake['proposals']) == 1 and intake['proposals'][0]['status'] == 'pending'
        assert not any(f['category'] == 'education' for f in detail['case_record']['facts'])
        routes = {r['track']: r for r in intake['routes']}
        assert routes['masters']['state'] == 'researchable'
        assert routes['masters']['question_ids'] == []
        assert routes['skilled_work']['state'] == 'conditional'
        assert routes['skilled_work']['question_ids']
        assert any(q['category'] == 'offer_details' for q in detail['case_record']['questions'])
        assert any('Immigration & Recognition is planned' in q['question']
                   for q in detail['case_record']['questions'])
        question = intake['brief']['questions'][0]
        assert question['affected_tracks'] == ['skilled_work'] and question['decision_impact']
        inbox = client.get('/case-inbox').json()
        assert any(c['id'] == cid and c['open_questions'] for c in inbox['cases'])
        with SessionLocal() as db:
            assignments = list(db.scalars(select(DepartmentAssignment).where(
                DepartmentAssignment.assessment_id == rid).order_by(DepartmentAssignment.id)))
            assert [a.department_id for a in assignments] == ['candidate_intelligence', 'university_placement', 'quality_assurance']
            assert json.loads(assignments[1].dependency_ids) == [assignments[0].id]
            assert 'Opened because: masters:' in assignments[1].objective
        assert [s for _, s, _ in calls] == ['intake', 'plan', 'university_programmes', 'research', 'verify']
        pid = intake['proposals'][0]['id']
        assert client.post(f'/candidates/{cid}/fact-proposals/{pid}/decision',
                           json={'action': 'accept', 'expected_profile_version': 999}).status_code == 409
        accepted = client.post(f'/candidates/{cid}/fact-proposals/{pid}/decision',
                               json={'action': 'accept', 'expected_profile_version': 1})
        assert accepted.status_code == 200 and accepted.json()['profile_version'] == 2
        record = client.get(f'/candidates/{cid}/case-record').json()
        fact = next(f for f in record['facts'] if f['id'] == accepted.json()['fact_id'])
        assert fact['verification_state'] == 'self_reported'
        assert client.post(f'/candidates/{cid}/fact-proposals/{pid}/decision',
                           json={'action': 'accept', 'expected_profile_version': 2}).status_code == 409


@pytest.mark.parametrize('expired,work_uses_certificate', [(False, False), (True, False), (False, True)])
def test_certificate_revision_invalidates_only_academic_dependency_and_reuses_safe_work(monkeypatch, expired, work_uses_certificate):
    calls = []
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setattr(workflow, 'run_loop', provider(calls, work_uses_certificate=work_uses_certificate))
    with TestClient(app) as client:
        client.post('/dispatch/control', json={'action': 'pause'})
        created = client.post('/candidates/triage', json=PROFILE).json()
        cid = created['candidate_id']
        certificate = dict(category='subject_credits', label='Transcript certificate', value=CERT_A,
                           origin='verified_document', verification_state='verified_document', source_quote=CERT_A)
        original = client.post(f'/candidates/{cid}/facts', json=certificate).json()['fact_id']
        first = client.post(f'/candidates/{cid}/assessments/reassess',
                            json={'expected_profile_version': 2}).json()['assessment_id']
        client.post('/dispatch/control', json={'action': 'resume'})
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'awaiting_approval'
        other = client.post('/candidates/triage', json={**PROFILE, 'name': 'Separate Synthetic Case'}).json()
        other_before = client.get(f"/candidates/{other['candidate_id']}/intelligence").json()
        if expired:
            with SessionLocal() as db:
                for doc in db.scalars(select(SourceDocument).where(SourceDocument.run_id == first)):
                    doc.retrieved_at = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
                db.commit()
        revision = client.post(f'/candidates/{cid}/facts/{original}/correct',
                               json={**certificate, 'value': CERT_B, 'source_quote': CERT_B})
        assert revision.status_code == 201
        replacement = revision.json()['fact_id']
        by_id = {f['id']: f for f in revision.json()['case_record']['facts']}
        assert by_id[original]['superseded_by_id'] == replacement
        assert by_id[replacement]['supersedes_id'] == original and by_id[replacement]['version'] == 2
        routes = {r['track']: r for r in client.get(f'/candidates/{cid}/intelligence').json()['routes']}
        assert routes['masters']['state'] == 'needs_refresh'
        assert routes['masters']['invalidated_by_fact_id'] == replacement
        assert routes['skilled_work']['state'] == ('needs_refresh' if work_uses_certificate else 'conditional')
        assert routes['skilled_work']['invalidated_by_fact_id'] == (replacement if work_uses_certificate else None)
        assert client.get(f"/candidates/{other['candidate_id']}/intelligence").json() == other_before
        refreshed = client.post(f'/candidates/{cid}/assessments/reassess',
                                json={'expected_profile_version': 3}).json()['assessment_id']
        research = next(p for rid, stage, p in calls if rid == refreshed and stage == 'university_programmes')
        assert [r['track'] for r in research['orchestrator_plan']['recommendations']] == ['masters']
        work_research = [p for rid, stage, p in calls if rid == refreshed and stage == 'research']
        if expired or work_uses_certificate:
            assert [r['track'] for r in work_research[0]['orchestrator_plan']['recommendations']] == ['skilled_work']
        else:
            assert not work_research
        current = client.get(f'/candidates/{cid}').json()
        assert current['current_status'] == 'awaiting_approval'
        assert current['research']['approved_ids'] == [] and current['dossiers'] == []
        assert all(e['excerpt'] == QUOTE for e in current['research']['evidence'])
        routes = {r['track']: r for r in current['intelligence']['routes']}
        assert routes['skilled_work']['reused_from_assessment_id'] == (None if expired or work_uses_certificate else first)
        with SessionLocal() as db:
            for requirement in current['research']['proposal']['options']:
                for eid in requirement['requirements'][0]['evidence_ids']:
                    assert db.get(Evidence, eid).run_id == refreshed
                if requirement.get('programme'):
                    for citation in requirement['programme']['citations']:
                        assert db.get(Evidence, citation['evidence_id']).run_id == refreshed
        historical = client.get(f'/candidates/{cid}?assessment_id={first}').json()
        assert historical['research']['proposal']['options']
        assert historical['intelligence']['brief']['profile_version'] == 2
        assert CERT_B not in json.dumps(historical['intelligence']['brief'])


def test_verified_fact_conflict_is_proposed_not_overwritten_and_tools_are_case_scoped(monkeypatch):
    calls = []
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setattr(workflow, 'run_loop', provider(calls, conflict=True))
    with TestClient(app) as client:
        client.post('/dispatch/control', json={'action': 'pause'})
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']
        recorded = client.post(f'/candidates/{cid}/facts', json={
            'category': 'education', 'label': 'Degree statement', 'value': 'Verified BEng synthetic degree',
            'origin': 'verified_document', 'verification_state': 'verified_document',
            'source_quote': 'Verified BEng synthetic degree',
        }).json()['fact_id']
        rid = client.post(f'/candidates/{cid}/assessments/reassess', json={'expected_profile_version': 2}).json()['assessment_id']
        client.post('/dispatch/control', json={'action': 'resume'})
        intake = client.get(f'/candidates/{cid}/intelligence').json()
        assert intake['brief']['conflicts'][0]['fact_ids'] == [recorded]
        pid = intake['proposals'][0]['id']
        assert client.post(f'/candidates/{cid}/fact-proposals/{pid}/decision',
                           json={'action': 'accept', 'expected_profile_version': 2}).status_code == 409
        with SessionLocal() as db:
            assert db.get(CandidateFact, recorded).superseded_by_id is None
            assert db.get(CandidateFact, recorded).value == 'Verified BEng synthetic degree'
        tools = intelligence.IntakeTools(rid)
        with pytest.raises(ValueError, match='exact'):
            tools.execute('propose_fact', dict(category='education', label='Invented',
                          value='PhD', document_ref='cv', source_quote='BSc computer science.'))
        with pytest.raises(ValueError, match='authorized'):
            tools.execute('read_case_document', {'document_ref': 'fact:2147483647'})
        with pytest.raises(ValueError, match='unavailable'):
            tools.execute('approve', {})
        other = client.post('/candidates/triage', json={**PROFILE, 'name': 'Other Synthetic'}).json()['candidate_id']
        assert client.get(f'/candidates/{other}/intelligence?assessment_id={rid}').status_code == 404
        assert client.post(f'/candidates/{other}/fact-proposals/{pid}/decision',
                           json={'action': 'reject', 'expected_profile_version': 1}).status_code == 404
        assert client.post(f'/candidates/{cid}/fact-proposals/{pid}/decision',
                           json={'action': 'reject', 'expected_profile_version': 2}).status_code == 200


def test_intake_retry_preserves_brief_proposals_and_handoff(monkeypatch):
    calls = []
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.setattr(workflow, 'run_loop', provider(calls, fail_chief=True))
    with TestClient(app) as client:
        created = client.post('/candidates/triage', json=PROFILE).json()
        cid, rid = created['candidate_id'], created['assessment_id']
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'failed'
        assert client.post(f'/candidates/{cid}/retry').status_code == 202
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'awaiting_approval'
        assert [s for _, s, _ in calls] == [
            'intake', 'plan', 'plan', 'university_programmes', 'research', 'verify',
        ]
        with SessionLocal() as db:
            assert len(list(db.scalars(select(IntakeBrief).where(IntakeBrief.assessment_id == rid)))) == 1
            assert len(list(db.scalars(select(FactProposal).where(FactProposal.assessment_id == rid)))) == 1
            assert len(list(db.scalars(select(IntakeRoute).where(IntakeRoute.assessment_id == rid)))) == 2


def test_no_goal_opens_only_intake_and_model_cannot_escalate_permissions():
    with TestClient(app) as client:
        created = client.post('/candidates/triage', json={
            **PROFILE, 'raw_cv_text': 'Synthetic case containing a qualification description but no stated next goal.',
        }).json()
        cid, rid = created['candidate_id'], created['assessment_id']
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'needs_review'
        assert detail['intelligence']['routes'] == []
        assert detail['case_record']['questions'][0]['category'] == 'career_goals'
        with SessionLocal() as db:
            assert [a.department_id for a in db.scalars(select(DepartmentAssignment).where(
                DepartmentAssignment.assessment_id == rid))] == ['candidate_intelligence']
        client.post('/dispatch/control', json={'action': 'pause'})
        created = client.post('/candidates/triage', json=PROFILE).json()
        with SessionLocal() as db:
            db.get(DispatchControl, 1).paused = False
            db.commit()
        claim = coordination.claim_next('demo')
        result = IntakeAnalysis(interests=[], conflicts=[], questions=[], limitations=['Synthetic tool denial test.'])

        def response(name, body):
            return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(
                model_dump=lambda **_: {'role': 'assistant', 'tool_calls': [
                    {'id': name, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(body)}}]}))])

        model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(side_effect=[
            response('approve', {}), response('finish_stage', result.model_dump()),
        ]))))
        with assignment_scope(*claim):
            with pytest.raises(HTTPException) as denied:
                coordination.director_only()
            assert denied.value.status_code == 403
            actual = agent_loop.run_loop(created['assessment_id'], 'intake', 'Read only', PROFILE,
                                         IntakeAnalysis, intelligence.IntakeTools(created['assessment_id']),
                                         intelligence.INTAKE_TOOLS, model)
            assert actual == result
            with pytest.raises(RuntimeError, match='Chief planning cannot use'):
                agent_loop.run_loop(created['assessment_id'], 'plan', 'Plan only', PROFILE,
                                    RoutePlan, intelligence.IntakeTools(created['assessment_id']),
                                    ('read_case_document',), model)
            with pytest.raises(ValueError, match='permission'):
                intelligence.IntakeTools(rid).execute('detect_inconsistencies', {})
        offered = {t['function']['name'] for t in model.chat.completions.create.call_args.kwargs['tools']}
        assert offered == set(intelligence.INTAKE_TOOLS) | {'finish_stage'}
        coordination.execute_claim(*claim)
        coordination.run_worker()


def test_intelligence_migration_rollback_preserves_prior_records():
    isolated = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(isolated)
    upgrade_case_inbox(isolated)
    upgrade_candidate_memory(isolated)
    upgrade_department_coordination(isolated)
    upgrade_candidate_intelligence(isolated)
    upgrade_candidate_intelligence(isolated)
    with isolated.begin() as connection:
        connection.execute(text(
            "INSERT INTO candidates (id,name,raw_cv_text,language_level,current_status,mode,profile_version) "
            "VALUES (1,'Synthetic rollback','Synthetic CV unchanged','B1','completed','demo',1)"))
        connection.execute(text(
            "INSERT INTO research_runs (id,candidate_id,version,profile_version,status,is_outdated,stage,steps,tokens,elapsed_seconds,approved_ids) "
            """VALUES (1,1,1,1,'completed',0,'done',2,3,4,'["prior-approved"]')"""))
    downgrade_candidate_intelligence(isolated)
    with isolated.connect() as connection:
        assert connection.execute(text('SELECT approved_ids FROM research_runs')).scalar_one() == '["prior-approved"]'
        assert connection.execute(text('SELECT raw_cv_text FROM candidates')).scalar_one() == 'Synthetic CV unchanged'
        assert connection.execute(text('SELECT count(*) FROM dispatch_control')).scalar_one() == 1
        assert connection.execute(text('SELECT id FROM schema_migrations WHERE id=:id'),
                                  {'id': CANDIDATE_INTELLIGENCE_MIGRATION}).first() is None
    upgrade_candidate_intelligence(isolated)
    isolated.dispose()

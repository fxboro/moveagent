"""Phase 2 tests: candidate memory, versioned reassessment, scoping, stale guards and migration."""
import json
from sqlalchemy import create_engine, select, text
from fastapi.testclient import TestClient

from backend.app import app
from backend.database import SessionLocal
from backend.migrations import (
    CANDIDATE_MEMORY_MIGRATION,
    downgrade_candidate_memory,
    upgrade_candidate_memory,
    upgrade_case_inbox,
)
from backend.models import Candidate, Evidence, GeneratedDossier, ResearchRun, SourceDocument
from backend.schemas import (
    Dossier, IntakeAnalysis, ResearchProposal, RoutePlan,
    UniversityProgrammeResearchProposal, VerificationReport,
)
from backend import research_workflow as workflow


PROFILE = {
    'name': 'Memory Synthetic',
    'raw_cv_text': 'BSc in mechanical engineering. Two years CAD design experience. Seeking study or work in Germany.',
    'language_level': 'A2',
}
SOURCE_QUOTE = 'Applicants must document German B2 proficiency via an accepted certificate such as Goethe-Zertifikat B2.'
CERT_QUOTE = 'Goethe-Zertifikat B2 passed with 86/100 on 2026-11-10.'


def test_language_certificate_reassessment_comparison_and_approval_isolation(monkeypatch):
    captured = []

    def fake_loop(rid, stage, instruction, payload, schema, tools, allowed):
        captured.append((rid, stage, payload))
        if stage == 'intake':
            has_certificate = any(f['category'] == 'languages' for f in payload['authorized_facts']['verified_documents'])
            return IntakeAnalysis(
                interests=[dict(track=t, document_ref='cv', source_quote=payload['cv'])
                           for t in ('masters', 'skilled_work', 'ausbildung', 'opportunity_card')],
                conflicts=[], questions=[] if has_certificate else [dict(
                    category='languages', question='Verified German B2 language certificate',
                    affected_tracks=['masters', 'skilled_work', 'ausbildung', 'opportunity_card'],
                    decision_impact='Document language evidence before assessing route-specific fit.')],
                limitations=['Synthetic provider fixture.'])
        if stage == 'plan':
            verified_langs = [
                f for f in payload['authorized_facts']['verified_documents']
                if f['category'] == 'languages'
            ]
            tracks = ['masters', 'skilled_work'] if verified_langs else ['ausbildung', 'opportunity_card']
            return RoutePlan.model_validate({
                'scores': dict(
                    direct_work_score=75 if verified_langs else 45,
                    masters_placement_score=82 if verified_langs else 50,
                    bachelors_placement_score=40,
                    ausbildung_placement_score=65,
                    strategic_monetization_flag='Synthetic assessment only',
                ),
                'recommendations': [
                    dict(
                        track=t,
                        rationale='Synthetic conditional route based on current facts.',
                        priority='primary' if i == 0 else 'alternative',
                        prerequisites_to_check=['Confirm official language certificate'],
                    )
                    for i, t in enumerate(tracks)
                ],
                'combination_strategy': 'Compare conditional routes as facts are verified.',
                'missing_profile_information': [] if verified_langs else ['Verified German B2 language certificate'],
            })
        if stage == 'university_programmes':
            doc = tools.store_document(
                'https://www.daad.de/en/studying-in-germany/requirements/',
                'Synthetic DAAD language requirements', SOURCE_QUOTE, [], 'http',
            )
            eid = tools.save_evidence(doc['document_id'], SOURCE_QUOTE, SOURCE_QUOTE)['evidence_id']
            has_b2 = any(
                f['category'] == 'languages' and 'B2' in (f['value'] or '')
                for f in payload['profile']['authorized_facts']['verified_documents']
            )
            fact_quote = CERT_QUOTE if has_b2 else 'BSc in mechanical engineering.'
            return UniversityProgrammeResearchProposal.model_validate({
                'options': [{
                    'id': 'masters-opt', 'track': 'masters', 'title': 'masters synthetic option',
                    'institution_or_authority': 'Synthetic authority',
                    'rationale': 'Synthetic conditional option for reassessment test.',
                    'requirements': [{
                        'claim': SOURCE_QUOTE, 'evidence_ids': [eid],
                        'candidate_fact': fact_quote, 'assessment': 'potential_match',
                    }],
                    'next_steps': ['Verify documents with authority'], 'unresolved_questions': [],
                    'programme': {
                        'institution': {'value': 'Synthetic University', 'evidence_ids': [eid]},
                        'degree': {'value': 'Master of Science', 'evidence_ids': [eid]},
                        'intake': {'value': 'Winter 2027', 'evidence_ids': [eid]},
                        'application_channel': {'value': 'University application portal', 'evidence_ids': [eid]},
                        'subject_requirements': [], 'credit_requirements': [],
                        'credit_equivalence': {'value': None, 'evidence_ids': []},
                        'language_requirements': [], 'fees': [], 'deadlines': [],
                        'candidate_evidence': [fact_quote], 'gaps': [],
                        'next_action': 'Verify the official programme requirements.',
                    },
                }],
                'unavailable_tracks': [], 'unavailable_reasons': [],
                'limitations': ['Synthetic test source only.'],
            })
        if stage == 'research':
            doc = tools.store_document(
                'https://www.daad.de/en/studying-in-germany/requirements/',
                'Synthetic DAAD language requirements',
                SOURCE_QUOTE,
                [],
                'http',
            )
            eid = tools.save_evidence(doc['document_id'], SOURCE_QUOTE, SOURCE_QUOTE)['evidence_id']
            tracks = [r['track'] for r in payload['orchestrator_plan']['recommendations']]
            has_b2 = any(
                f['category'] == 'languages' and 'B2' in (f['value'] or '')
                for f in payload['profile']['authorized_facts']['verified_documents']
            )
            options = []
            for track in tracks:
                # In v2, quote comes strictly from the versioned verified fact (NOT raw_cv_text!)
                fact_quote = CERT_QUOTE if has_b2 else 'BSc in mechanical engineering.'
                options.append(dict(
                    id=f'{track}-opt',
                    track=track,
                    title=f'{track} synthetic option',
                    institution_or_authority='Synthetic authority',
                    rationale='Synthetic conditional option for reassessment test.',
                    requirements=[dict(
                        claim=SOURCE_QUOTE,
                        evidence_ids=[eid],
                        candidate_fact=fact_quote,
                        assessment='potential_match',
                    )],
                    next_steps=['Verify documents with authority'],
                    unresolved_questions=[],
                ))
            return ResearchProposal.model_validate({
                'options': options,
                'unavailable_tracks': [],
                'limitations': ['Synthetic test source only.'],
            })
        if stage == 'verify':
            options = payload['proposal']['options']
            return VerificationReport(
                reviews=[
                    dict(option_id=o['id'], requirement_index=index, verdict='supported', reason='Exact quote verified.')
                    for o in options for index, _ in enumerate(o['requirements'])
                ],
                limitations=['Eligibility remains undetermined.'],
            )
        assert stage == 'draft'
        return Dossier(
            motivation_letter='Synthetic motivation letter for approved route. Verify all details before use.',
            cover_letter='Synthetic cover letter for approved route. No eligibility is implied.',
            email_draft='Synthetic enquiry email regarding official programme requirements.',
        )

    monkeypatch.setattr(workflow, 'run_loop', fake_loop)
    monkeypatch.setenv('AGENT_MODE', 'live')

    with TestClient(app) as client:
        created = client.post('/candidates/triage', json=PROFILE)
        assert created.status_code == 202
        cid = created.json()['candidate_id']
        v1_id = created.json()['assessment_id']

        d1 = client.get(f'/candidates/{cid}').json()
        assert d1['current_status'] == 'awaiting_approval'
        assert d1['research']['assessment_id'] == v1_id
        assert d1['research']['version'] == 1
        assert d1['profile_version'] == 1
        assert len(d1['case_record']['questions']) == 1
        qid = d1['case_record']['questions'][0]['id']

        # Approve and complete assessment v1
        approve_v1 = client.post(
            f'/candidates/{cid}/research/approve',
            json={
                'option_ids': ['ausbildung-opt'],
                'acknowledge_uncertainty': True,
                'review_note': 'Approved v1 Ausbildung draft while language certificate is pending.',
                'assessment_id': v1_id,
                'profile_version': 1,
            },
        )
        assert approve_v1.status_code == 202
        d1_done = client.get(f'/candidates/{cid}').json()
        assert d1_done['current_status'] == 'completed'
        assert len(d1_done['dossiers']) == 3

        # Answer the missing-information question with a verified B2 language certificate
        answered = client.post(
            f'/candidates/{cid}/questions/{qid}/answer',
            json={
                'answer_text': 'Goethe-Zertifikat B2 (86/100)',
                'category': 'languages',
                'label': 'German B2 language certificate',
                'origin': 'verified_document',
                'verification_state': 'verified_document',
                'recorded_date': '2026-11-10',
                'source_quote': CERT_QUOTE,
            },
        )
        assert answered.status_code == 200
        assert answered.json()['profile_version'] == 2

        # Original CV text must stay intact; v1 must be marked outdated
        after_fact = client.get(f'/candidates/{cid}').json()
        assert after_fact['raw_cv_text'] == PROFILE['raw_cv_text']
        assert after_fact['research']['is_outdated'] is True
        assert 'outdated' in (after_fact['research']['outdated_reason'] or '').lower() or 'reassessment' in (after_fact['research']['outdated_reason'] or '').lower()

        # Request versioned reassessment v2
        reassess = client.post(
            f'/candidates/{cid}/assessments/reassess',
            json={'reason': 'Added verified German B2 certificate', 'expected_profile_version': 2},
        )
        assert reassess.status_code == 202
        v2_id = reassess.json()['assessment_id']
        assert v2_id != v1_id
        assert reassess.json()['version'] == 2

        # Check v2 completed verification using exact quote from versioned fact (not in raw_cv_text)
        d2 = client.get(f'/candidates/{cid}').json()
        assert d2['current_status'] == 'awaiting_approval', d2.get('error')
        assert d2['research']['assessment_id'] == v2_id
        assert d2['research']['version'] == 2
        assert d2['research']['approved_ids'] == []
        assert 'masters-opt' in d2['research']['verification']['eligible_option_ids']
        assert d2['dossiers'] == []  # Old approval did NOT unlock v2 drafts
        assert client.get(f'/candidates/{cid}/export/pdf').status_code == 409

        # Stale browser tab submitting v1 assessment_id or profile_version=1 is rejected
        stale_approval = client.post(
            f'/candidates/{cid}/research/approve',
            json={
                'option_ids': ['masters-opt'],
                'acknowledge_uncertainty': True,
                'review_note': 'Stale tab trying to approve with old assessment id.',
                'assessment_id': v1_id,
                'profile_version': 2,
            },
        )
        assert stale_approval.status_code == 409
        stale_pv = client.post(
            f'/candidates/{cid}/research/approve',
            json={
                'option_ids': ['masters-opt'],
                'acknowledge_uncertainty': True,
                'review_note': 'Stale tab trying to approve with old profile version.',
                'assessment_id': v2_id,
                'profile_version': 1,
            },
        )
        assert stale_pv.status_code == 409

        # Prior assessment v1 evidence, approval, and dossiers remain preserved read-only
        v1_hist = client.get(f'/candidates/{cid}?assessment_id={v1_id}').json()
        assert v1_hist['research']['assessment_id'] == v1_id
        assert v1_hist['research']['is_active'] is False
        assert v1_hist['research']['approved_ids'] == ['ausbildung-opt']
        assert len(v1_hist['research']['evidence']) == 1
        assert len(v1_hist['dossiers']) == 3
        assert client.get(f'/candidates/{cid}/export/pdf?assessment_id={v1_id}').status_code == 200

        # Compare v1 and v2
        cmp = client.get(f'/candidates/{cid}/assessments/compare?from_run_id={v1_id}&to_run_id={v2_id}').json()
        assert cmp['from_assessment']['version'] == 1
        assert cmp['to_assessment']['version'] == 2
        assert any(f['label'] == 'German B2 language certificate' for f in cmp['facts_changed'])
        assert 'masters' in cmp['tracks_added']
        assert any('previous approvals never unlock' in item.lower() for item in cmp['recheck_items'])


def test_verification_boundaries_unknowns_and_fact_superseding():
    with TestClient(app) as client:
        cid = client.post('/candidates/triage', json=PROFILE).json()['candidate_id']

        # Self-reported origin cannot be marked verified_document
        bad_origin = client.post(
            f'/candidates/{cid}/facts',
            json={
                'category': 'funding',
                'label': 'Blocked account',
                'value': '11904 EUR',
                'origin': 'candidate_statement',
                'verification_state': 'verified_document',
                'source_quote': 'Candidate said they have funds',
            },
        )
        assert bad_origin.status_code == 422

        # Verified document requires exact quote
        missing_quote = client.post(
            f'/candidates/{cid}/facts',
            json={
                'category': 'funding',
                'label': 'Blocked account',
                'value': '11904 EUR',
                'origin': 'verified_document',
                'verification_state': 'verified_document',
            },
        )
        assert missing_quote.status_code == 422

        # Unknown value is allowed
        unknown = client.post(
            f'/candidates/{cid}/facts',
            json={
                'category': 'offer_details',
                'label': 'German employment offer',
                'value': None,
                'origin': 'consultant_note',
                'verification_state': 'unknown',
            },
        )
        assert unknown.status_code == 201
        fact_v1 = unknown.json()['fact_id']

        # Supersede unknown with self-reported statement
        corrected = client.post(
            f'/candidates/{cid}/facts/{fact_v1}/correct',
            json={
                'category': 'offer_details',
                'label': 'German employment offer',
                'value': 'Interviewing with synthetic engineering firm in Munich',
                'origin': 'candidate_statement',
                'verification_state': 'self_reported',
            },
        )
        assert corrected.status_code == 201
        record = corrected.json()['case_record']
        by_id = {f['id']: f for f in record['facts']}
        fact_v2 = corrected.json()['fact_id']
        assert by_id[fact_v1]['superseded_by_id'] == fact_v2
        assert by_id[fact_v1]['is_current'] is False
        assert by_id[fact_v2]['supersedes_id'] == fact_v1
        assert by_id[fact_v2]['version'] == 2
        assert by_id[fact_v2]['verification_state'] == 'self_reported'

        # Cannot supersede an already-superseded fact
        double_correct = client.post(
            f'/candidates/{cid}/facts/{fact_v1}/correct',
            json={
                'category': 'offer_details',
                'label': 'German employment offer',
                'value': 'Another value',
                'origin': 'consultant_note',
                'verification_state': 'self_reported',
            },
        )
        assert double_correct.status_code == 409


def test_cross_candidate_fact_question_and_assessment_isolation():
    with TestClient(app) as client:
        c1 = client.post('/candidates/triage', json={**PROFILE, 'name': 'Candidate One'}).json()
        c2 = client.post('/candidates/triage', json={**PROFILE, 'name': 'Candidate Two'}).json()
        cid1, run1 = c1['candidate_id'], c1['assessment_id']
        cid2 = c2['candidate_id']

        added = client.post(
            f'/candidates/{cid1}/facts',
            json={
                'category': 'funding',
                'label': 'Candidate One private funding',
                'value': '12000 EUR synthetic savings',
                'origin': 'candidate_statement',
                'verification_state': 'self_reported',
            },
        )
        assert added.status_code == 201
        f1 = added.json()['fact_id']
        q1 = client.get(f'/candidates/{cid1}/case-record').json()['questions'][0]['id']

        # Candidate 2 cannot see Candidate 1's facts
        rec2 = client.get(f'/candidates/{cid2}/case-record').json()
        assert all(f['candidate_id'] == cid2 for f in rec2['facts'])
        assert 'Candidate One private funding' not in json.dumps(rec2)

        # Candidate 2 cannot modify Candidate 1's fact, answer Candidate 1's question, or inspect Candidate 1's assessment
        assert client.post(
            f'/candidates/{cid2}/facts/{f1}/correct',
            json={
                'category': 'funding',
                'label': 'Hijack',
                'value': '0',
                'origin': 'consultant_note',
                'verification_state': 'self_reported',
            },
        ).status_code == 404
        assert client.post(
            f'/candidates/{cid2}/questions/{q1}/answer',
            json={'answer_text': 'Cross candidate answer', 'verification_state': 'self_reported'},
        ).status_code == 404
        assert client.get(f'/candidates/{cid2}?assessment_id={run1}').status_code == 404
        assert client.get(f'/candidates/{cid2}/assessments/compare?from_run_id={run1}').status_code == 404


def test_stale_worker_blocked_and_changed_failed_run_cannot_resume(monkeypatch):
    monkeypatch.setenv('AGENT_MODE', 'live')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    with TestClient(app) as client:
        created = client.post('/candidates/triage', json=PROFILE).json()
        cid, run1 = created['candidate_id'], created['assessment_id']
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'failed'

        # Unchanged interrupted run CAN resume
        assert client.post(f'/candidates/{cid}/retry').status_code == 202
        assert client.get(f'/candidates/{cid}').json()['current_status'] == 'failed'

        # Add a material fact -> retry of outdated failed run must be blocked with 409
        assert client.post(
            f'/candidates/{cid}/facts',
            json={
                'category': 'languages',
                'label': 'German B1 certificate',
                'value': 'Telc B1',
                'origin': 'candidate_statement',
                'verification_state': 'self_reported',
            },
        ).status_code == 201
        assert client.post(f'/candidates/{cid}/retry').status_code == 409

        # Direct call to old worker with stale profile_version=1 must NOT release drafts or mutate candidate
        workflow.draft_research_candidate(cid, run1, expected_profile_version=1)
        detail = client.get(f'/candidates/{cid}').json()
        assert detail['current_status'] == 'failed'
        assert detail['dossiers'] == []


def test_pre_upgrade_database_migrates_with_all_records_intact_and_rolls_back():
    isolated = create_engine('sqlite:///:memory:')
    with isolated.begin() as conn:
        conn.execute(text('''
            CREATE TABLE candidates (
                id INTEGER PRIMARY KEY,
                name VARCHAR NOT NULL,
                raw_cv_text TEXT NOT NULL,
                language_level VARCHAR NOT NULL,
                current_status VARCHAR NOT NULL,
                mode VARCHAR NOT NULL,
                error TEXT,
                created_at VARCHAR
            )
        '''))
        conn.execute(text('''
            CREATE TABLE research_runs (
                id INTEGER PRIMARY KEY,
                candidate_id INTEGER NOT NULL UNIQUE REFERENCES candidates(id),
                stage VARCHAR NOT NULL DEFAULT 'plan',
                plan TEXT,
                proposals TEXT,
                verification TEXT,
                approved_ids TEXT,
                review_note TEXT,
                steps INTEGER NOT NULL DEFAULT 0,
                tokens INTEGER NOT NULL DEFAULT 0,
                elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                created_at VARCHAR
            )
        '''))
        conn.execute(text('''
            CREATE TABLE generated_dossiers (
                id INTEGER PRIMARY KEY,
                candidate_id INTEGER REFERENCES candidates(id),
                document_type VARCHAR,
                content TEXT,
                is_approved_by_human BOOLEAN DEFAULT 0
            )
        '''))
        conn.execute(text(
            "INSERT INTO candidates (id, name, raw_cv_text, language_level, current_status, mode) "
            "VALUES (1, 'Legacy Pre-Upgrade', 'Legacy CV text', 'B1', 'completed', 'demo'), "
            "(2, 'Research Pre-Upgrade', 'Research CV text', 'B2', 'completed', 'live')"
        ))
        conn.execute(text(
            "INSERT INTO research_runs (id, candidate_id, stage, review_note, steps) "
            "VALUES (10, 2, 'completed', 'Pre-upgrade review', 4)"
        ))
        conn.execute(text(
            "INSERT INTO generated_dossiers (id, candidate_id, document_type, content, is_approved_by_human) "
            "VALUES (100, 1, 'motivation_letter', 'Legacy draft', 1), "
            "(101, 2, 'motivation_letter', 'Research draft v1', 1)"
        ))

    upgrade_case_inbox(isolated)
    upgrade_candidate_memory(isolated)
    # Idempotent repeat run
    upgrade_candidate_memory(isolated)

    with isolated.begin() as conn:
        assert conn.execute(text('SELECT COUNT(*) FROM candidates')).scalar_one() == 2
        assert conn.execute(text('SELECT active_run_id FROM candidates WHERE id=2')).scalar_one() == 10
        assert conn.execute(text('SELECT run_id FROM generated_dossiers WHERE id=101')).scalar_one() == 10
        assert conn.execute(text('SELECT run_id FROM generated_dossiers WHERE id=100')).scalar_one() is None
        # UNIQUE(candidate_id) is removed: a second versioned run can be inserted for candidate 2
        conn.execute(text(
            "INSERT INTO research_runs (id, candidate_id, version, profile_version, status, stage) "
            "VALUES (11, 2, 2, 2, 'queued', 'plan')"
        ))
        assert conn.execute(text('SELECT COUNT(*) FROM research_runs WHERE candidate_id=2')).scalar_one() == 2
        assert conn.execute(
            text('SELECT id FROM schema_migrations WHERE id=:id'),
            {'id': CANDIDATE_MEMORY_MIGRATION},
        ).scalar_one() == CANDIDATE_MEMORY_MIGRATION

    downgrade_candidate_memory(isolated)
    with isolated.connect() as conn:
        assert conn.execute(text('SELECT COUNT(*) FROM candidates')).scalar_one() == 2
        assert conn.execute(text('SELECT COUNT(*) FROM generated_dossiers')).scalar_one() == 2
        assert conn.execute(text('SELECT COUNT(*) FROM research_runs')).scalar_one() == 1
        tables = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert 'candidate_facts' not in tables
        assert 'case_timeline' not in tables
        assert 'case_questions' not in tables
        assert conn.execute(
            text('SELECT id FROM schema_migrations WHERE id=:id'),
            {'id': CANDIDATE_MEMORY_MIGRATION},
        ).first() is None
    isolated.dispose()

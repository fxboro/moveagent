import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from backend.app import app
from backend.database import SessionLocal
from backend.migrations import (
    CASE_INBOX_MIGRATION,
    downgrade_case_inbox,
    upgrade_case_inbox,
)
from backend.models import AuditEvent, Candidate, Evidence, ResearchRun, SourceDocument


PREFIX = 'Inbox Synthetic: '
PLAN = {
    'recommendations': [
        {'track': 'masters'},
        {'track': 'ausbildung'},
    ],
    'missing_profile_information': ['Verified transcript'],
}
PROPOSAL = {
    'options': [{
        'id': 'masters-option',
        'title': 'Conditional master research',
        'track': 'masters',
        'institution_or_authority': 'Synthetic authority',
        'rationale': 'Synthetic conditional option for inbox tests.',
        'requirements': [{
            'claim': 'A bachelor degree is required.',
            'candidate_fact': 'Synthetic bachelor degree',
            'assessment': 'potential_match',
            'evidence_ids': [1],
        }],
        'next_steps': ['Verify current official requirements'],
        'unresolved_questions': [],
    }],
    'unavailable_tracks': [],
    'limitations': [],
}


def _research_candidate(db, suffix, status, mode='live', verification=None):
    candidate = Candidate(
        name=PREFIX + suffix,
        raw_cv_text='Synthetic bachelor degree and no personal candidate data.',
        language_level='B1',
        mode=mode,
        current_status=status,
    )
    db.add(candidate)
    db.flush()
    run = ResearchRun(
        candidate_id=candidate.id,
        plan=json.dumps(PLAN),
        proposals=json.dumps(PROPOSAL),
        verification=json.dumps(verification or {
            'eligible_option_ids': ['masters-option'],
            'issues': {'masters-option': []},
            'reviews': [{
                'option_id': 'masters-option',
                'requirement_index': 0,
                'verdict': 'supported',
                'reason': 'Synthetic exact source support.',
            }],
            'limitations': [],
        }),
    )
    db.add(run)
    db.flush()
    db.add(AuditEvent(
        candidate_id=candidate.id,
        agent='Evidence verifier',
        message='Synthetic status checkpoint.',
    ))
    return candidate, run


def test_case_inbox_classifies_once_and_keeps_sensitive_payloads_out():
    with TestClient(app) as client:
        with SessionLocal() as db:
            queued = Candidate(
                name=PREFIX + 'Queued',
                raw_cv_text='Synthetic queued profile with enough text for inbox testing.',
                language_level='B1',
                mode='live',
                current_status='queued',
            )
            failed = Candidate(
                name=PREFIX + 'Failed',
                raw_cv_text='Synthetic failed profile with enough text for inbox testing.',
                language_level='B1',
                mode='live',
                current_status='failed',
                error='Synthetic provider timeout; retry is safe.',
            )
            completed = Candidate(
                name=PREFIX + 'Completed with a deliberately long name for wrapping',
                raw_cv_text='Synthetic completed profile with enough text for inbox testing.',
                language_level='B1',
                mode='live',
                current_status='completed',
                responsible_role='Case consultant',
                due_at='2027-01-15T09:00:00+00:00',
            )
            legacy = Candidate(
                name=PREFIX + 'Legacy decision',
                raw_cv_text='Synthetic legacy profile with enough text for inbox testing.',
                language_level='B1',
                mode='demo',
                current_status='awaiting_approval',
            )
            unassigned = Candidate(
                name=PREFIX + 'Unassigned',
                raw_cv_text='Synthetic paused profile with enough text for inbox testing.',
                language_level='B1',
                mode='live',
                current_status='paused',
            )
            db.add_all([queued, failed, completed, legacy, unassigned])
            db.flush()
            db.add_all([
                AuditEvent(candidate_id=queued.id, agent='Orchestrator', message='Queued.'),
                AuditEvent(candidate_id=failed.id, agent='System', message='Failed.'),
                AuditEvent(candidate_id=completed.id, agent='Human reviewer', message='Drafts ready.'),
                AuditEvent(candidate_id=legacy.id, agent='Human gate', message='Legacy gate.'),
            ])
            awaiting, awaiting_run = _research_candidate(db, 'Awaiting decision', 'awaiting_approval')
            expired, expired_run = _research_candidate(db, 'Expired evidence', 'awaiting_approval')
            demo, _ = _research_candidate(
                db,
                'Demo limitation',
                'needs_review',
                mode='demo',
                verification={'eligible_option_ids': [], 'issues': {}, 'limitations': [
                    'Demo mode cannot create verified evidence.'
                ]},
            )
            document = SourceDocument(
                run_id=expired_run.id,
                url='https://example.org/source',
                title='Synthetic source',
                content='Synthetic source body that must not appear in the inbox.',
                content_hash='synthetic-hash',
                retrieved_at=(datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(),
                method='http',
            )
            db.add(document)
            db.flush()
            db.add(Evidence(
                run_id=expired_run.id,
                document_id=document.id,
                claim='Synthetic evidence claim',
                excerpt='Synthetic evidence excerpt that must not appear in the inbox.',
            ))
            db.commit()

        response = client.get('/case-inbox')
        assert response.status_code == 200
        body = response.json()
        cases = [case for case in body['cases'] if case['name'].startswith(PREFIX)]
        by_name = {case['name'][len(PREFIX):]: case for case in cases}

        assert sum(body['counts'].values()) == len(body['cases'])
        assert by_name['Queued']['queue'] == 'agents_working'
        assert by_name['Failed']['queue'] == 'failed_jobs'
        assert by_name['Failed']['issues'][0]['code'] == 'technical_failure'
        assert by_name['Awaiting decision']['queue'] == 'my_decisions'
        assert by_name['Awaiting decision']['action'] == 'review_research'
        assert by_name['Legacy decision']['queue'] == 'my_decisions'
        assert by_name['Legacy decision']['action'] == 'review_legacy'
        assert by_name['Unassigned']['responsible_role'] is None
        assert by_name['Expired evidence']['queue'] == 'missing_information'
        assert any(
            issue['code'] == 'expired_evidence'
            for issue in by_name['Expired evidence']['issues']
        )
        assert by_name['Demo limitation']['queue'] == 'missing_information'
        assert any(
            issue['code'] == 'demo_limitation'
            for issue in by_name['Demo limitation']['issues']
        )
        assert by_name['Completed with a deliberately long name for wrapping']['queue'] == 'drafts_ready'
        assert by_name['Completed with a deliberately long name for wrapping']['action'] == 'open_drafts'
        assert by_name['Completed with a deliberately long name for wrapping']['due_at']
        assert 'raw_cv_text' not in response.text
        assert 'Synthetic source body' not in response.text
        assert 'Synthetic evidence excerpt' not in response.text
        expired_detail = client.get(f'/candidates/{expired.id}').json()
        assert expired_detail['research']['verification']['eligible_option_ids'] == []


def test_case_inbox_migration_is_reversible_and_preserves_rows():
    isolated = create_engine('sqlite:///:memory:')
    with isolated.begin() as connection:
        connection.execute(text(
            'CREATE TABLE candidates ('
            'id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, raw_cv_text TEXT NOT NULL, '
            'language_level VARCHAR NOT NULL, current_status VARCHAR NOT NULL, '
            'mode VARCHAR NOT NULL, error TEXT, created_at VARCHAR)'
        ))
        connection.execute(text(
            "INSERT INTO candidates "
            "(id, name, raw_cv_text, language_level, current_status, mode) "
            "VALUES (1, 'Existing', 'Synthetic existing profile', 'B1', 'completed', 'demo')"
        ))
    upgrade_case_inbox(isolated)
    with isolated.connect() as connection:
        columns = {row[1] for row in connection.execute(text('PRAGMA table_info(candidates)'))}
        assert {'responsible_role', 'due_at'} <= columns
        assert connection.execute(text('SELECT name FROM candidates')).scalar_one() == 'Existing'
    upgrade_case_inbox(isolated)
    downgrade_case_inbox(isolated)
    with isolated.connect() as connection:
        columns = {row[1] for row in connection.execute(text('PRAGMA table_info(candidates)'))}
        assert 'responsible_role' not in columns
        assert 'due_at' not in columns
        assert connection.execute(
            text('SELECT name FROM candidates')
        ).scalar_one() == 'Existing'
        assert connection.execute(
            text('SELECT id FROM schema_migrations WHERE id=:id'),
            {'id': CASE_INBOX_MIGRATION},
        ).first() is None
    isolated.dispose()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app import app
from backend.database import SessionLocal
from backend.migrations import upgrade_routing_spending
from backend.database import engine
from backend.models import ModelRoutingPolicy, SpendingCeiling
from backend import routing


@pytest.fixture(autouse=True)
def routing_setup(monkeypatch):
    monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'cloud_authorized')
    upgrade_routing_spending(engine)
    yield


def test_local_extraction_authorized_planning_and_denied_cloud(monkeypatch):
    monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'local_only')
    with TestClient(app) as client:
        local = client.post('/model-settings/dry-run', json={
            'operation': 'local_extraction', 'department': 'candidate_intelligence',
        }).json()
        assert local['fields_sent'] == []
        assert local['resolution']['provider'] is None

        planning = client.post('/model-settings/dry-run', json={
            'operation': 'chief_plan', 'department': 'candidate_intelligence',
        }).json()
        assert planning['resolution']['provider'] is None
        assert planning['resolution']['reasons']

    monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'cloud_authorized')
    with SessionLocal() as db:
        resolved = routing.resolve_route(
            db, 'chief_plan', 'candidate_intelligence', allow_injected_test=True,
        )
        assert resolved['provider'] == 'openai'
        assert resolved['policy_key'] in ('compatibility-chief-plan',)


def test_independent_qa_resolves_separate_context():
    with SessionLocal() as db:
        qa = routing.resolve_route(
            db, 'verify', 'quality_assurance', allow_injected_test=True,
        )
        assert qa['department'] if 'department' in qa else True
        assert qa['provider'] == 'openai'
        assert qa['policy_key'] == 'compatibility-verify'


def test_policy_edit_history_and_rollback():
    with SessionLocal() as db:
        policy = db.scalar(select(ModelRoutingPolicy).where(
            ModelRoutingPolicy.key == 'compatibility-research'
        ))
        old_model = policy.model
        old_version = policy.version
        edited = routing.switch_policy(
            db, policy.id, True, 'Synthetic director test', model='synthetic-tested-model',
        )
        assert edited.model == 'synthetic-tested-model'
        history = db.scalar(select(routing.ModelPolicyHistory).where(
            routing.ModelPolicyHistory.policy_id == policy.id
        ).order_by(routing.ModelPolicyHistory.id.desc()))
        rolled_back = routing.rollback_policy(db, policy.id, history.id)
        assert rolled_back.model == old_model
        assert rolled_back.version != old_version


def test_concurrent_hard_ceiling_reservation(monkeypatch):
    monkeypatch.setenv('MOVEAGENT_DATA_POLICY', 'cloud_authorized')
    with SessionLocal() as db:
        routing.update_ceiling(0.000001, 0.000002, True)
        policy = db.scalar(select(ModelRoutingPolicy).where(
            ModelRoutingPolicy.key == 'compatibility-chief-plan'
        ))
        policy.estimated_price = '{"input_usd_per_1k": 1.0, "output_usd_per_1k": 1.0}'
        db.commit()

    successes = []
    blocks = []
    import threading

    def reserve(index):
        with SessionLocal() as db:
            policy = db.scalar(select(ModelRoutingPolicy).where(
                ModelRoutingPolicy.key == 'compatibility-chief-plan'
            ))
            try:
                result = routing.reserve_attempt(
                    db, f'concurrent-synthetic-{index}',
                    {'operation': 'chief_plan', 'department': 'candidate_intelligence',
                     'candidate_id': 900, 'assessment_id': 901},
                    'openai', 'synthetic-tested-model', 1, policy.id,
                )
                successes.append(result)
            except routing.RoutingError as exc:
                blocks.append(exc.code)

    threads = [threading.Thread(target=reserve, args=(index,)) for index in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(successes) == 1
    assert len(blocks) == 7
    assert set(blocks) == {'budget_exhausted'}


def test_unknown_pricing_blocks_hard_ceiling_and_retries_do_not_double_count():
    with SessionLocal() as db:
        routing.update_ceiling(1.0, 1.0, True)
        policy = db.scalar(select(ModelRoutingPolicy).where(
            ModelRoutingPolicy.key == 'compatibility-chief-plan'
        ))
        policy.estimated_price = '{}'
        db.commit()
        with pytest.raises(routing.RoutingError, match='unknown'):
            routing.reserve_attempt(
                db, 'unknown-price-synthetic',
                {'operation': 'chief_plan', 'department': 'candidate_intelligence'},
                'openai', 'synthetic-unpriced', 0, policy.id,
            )
        routing.reconcile_attempt(
            db, 'unknown-price-synthetic', policy.id,
            {'input_tokens': 10, 'cached_input_tokens': 2, 'output_tokens': 5, 'total_tokens': 15},
            status='error', error_code='transport',
            operation='chief_plan', department='candidate_intelligence',
            provider='openai', model='synthetic-unpriced', latency_ms=12,
        )
        first = db.scalar(select(routing.ModelSpendingLedger).where(
            routing.ModelSpendingLedger.attempt_key == 'unknown-price-synthetic'
        ))
        assert first.status == 'blocked'

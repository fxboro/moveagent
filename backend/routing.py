"""Application-owned model routing and conservative spending controls."""
import json
import os
import threading
import time
from contextlib import contextmanager
from sqlalchemy.exc import OperationalError
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from .database import SessionLocal
from .models import (
    ModelRoutingPolicy, ModelPolicyHistory, SpendingCeiling,
    ModelSpendingLedger, ModelUsage,
)
from .privacy import data_policy
from .local_inference import local_status
from .assignment_scope import CURRENT_SPENDING_METADATA

_spending_lock = threading.Lock()


@contextmanager
def spending_session():
    marker = CURRENT_SPENDING_METADATA.set(True)
    try:
        with SessionLocal() as db:
            yield db
    finally:
        CURRENT_SPENDING_METADATA.reset(marker)


class RoutingError(RuntimeError):
    def __init__(self, code: str, message: str, reason: str | None = None):
        super().__init__(message)
        self.code = code
        self.reason = reason or code


def _utcnow():
    return datetime.now(timezone.utc)


def _micro(value: str | float | int | None) -> int | None:
    if value is None:
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount < 0:
        return None
    return int(round(amount * 1_000_000))


def policy_json(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def policy_list(value: str) -> list[str]:
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    except (TypeError, json.JSONDecodeError):
        return []


def provider_readiness(provider: str, model: str, protocol: str) -> dict[str, Any]:
    if provider == 'openai':
        protocol_ok = protocol == 'openai-chat-completions'
        key = bool(os.getenv('OPENAI_API_KEY'))
        base_url = os.getenv('OPENAI_BASE_URL') or 'https://api.openai.com/v1'
        return {
            'status': 'ready' if protocol_ok and key else ('missing_credentials' if protocol_ok else 'unsupported_protocol'),
            'model': model,
            'protocol': protocol,
            'endpoint_configured': bool(base_url),
            'setup': '' if protocol_ok and key else 'Configure OPENAI_API_KEY and a tested OpenAI-compatible chat-completions route.',
        }
    if provider == 'ollama':
        status = local_status()
        return {
            'status': status['status'],
            'model': status['model'],
            'protocol': protocol,
            'endpoint_configured': True,
            'setup': status['setup'],
        }
    return {
        'status': 'unassigned',
        'model': model,
        'protocol': protocol,
        'endpoint_configured': False,
        'setup': 'No provider or protocol is assigned.',
    }


def required_capabilities(operation: str) -> list[str]:
    from .model_gateway import GATEWAY_OPERATIONS
    declared = GATEWAY_OPERATIONS.get(operation)
    if declared is not None:
        return list(declared.required_capabilities)
    return {
        'intake': ['tool_calls', 'structured_output'],
        'chief_plan': ['tool_calls', 'structured_output'],
        'research': ['tool_calls', 'structured_output', 'external_tools'],
        'verify': ['tool_calls', 'structured_output', 'separate_qa_context'],
        'draft': ['tool_calls', 'structured_output'],
        'legacy': ['tool_calls', 'structured_output'],
        'local_extraction': ['local', 'json_schema'],
        'economical_routine': ['tool_calls', 'structured_output'],
        'standard_research': ['tool_calls', 'structured_output'],
        'standard_planning': ['tool_calls', 'structured_output'],
        'complex_review': ['tool_calls', 'structured_output', 'reasoning'],
        'visual_analysis': ['vision'],
    }.get(operation, [])


def resolve_route(db, operation: str, department: str | None, estimated_micro_usd: int = 0,
                  allow_injected_test: bool = False,
                  estimated_tokens: tuple[int, int] | None = None) -> dict[str, Any]:
    policy_permissions = data_policy()
    policies = list(db.scalars(
        select(ModelRoutingPolicy).where(
            ModelRoutingPolicy.operation == operation,
            ModelRoutingPolicy.enabled == True,
            ModelRoutingPolicy.active == True,
        ).order_by(ModelRoutingPolicy.preference.asc(), ModelRoutingPolicy.id.asc())
    ))
    exact = [p for p in policies if p.department == department]
    wildcard = [p for p in policies if p.department is None]
    ordered = exact + wildcard
    reasons: list[str] = []
    for policy in ordered:
        data = policy_json(policy.data_permissions)
        if not data.get(policy_permissions, False):
            reasons.append(f'{policy.key}: denied by {policy_permissions} data permissions')
            continue
        capabilities = set(policy_list(policy.capabilities))
        missing = set(required_capabilities(operation)) - capabilities
        if missing:
            reasons.append(f'{policy.key}: missing capabilities {", ".join(sorted(missing))}')
            continue
        readiness = provider_readiness(policy.provider, policy.model, policy.protocol)
        if allow_injected_test and policy.provider == 'openai' and readiness['status'] == 'missing_credentials':
            readiness = {**readiness, 'status': 'ready'}
        if readiness['status'] not in ('ready', 'available'):
            reasons.append(f'{policy.key}: provider unavailable ({readiness["status"]})')
            continue
        ceiling = db.get(SpendingCeiling, 1)
        if ceiling and ceiling.hard:
            price = policy_json(policy.estimated_price)
            known = bool(price.get('input_usd_per_1k') is not None
                         and price.get('output_usd_per_1k') is not None)
            if not known:
                reasons.append(f'{policy.key}: blocked by hard ceiling because pricing is unknown')
                continue
            route_estimate = (
                estimate_micro_usd(policy, *estimated_tokens)
                if estimated_tokens is not None else estimated_micro_usd
            )
            if route_estimate and _ceiling_exhausted(db, ceiling, route_estimate):
                reasons.append(f'{policy.key}: remaining budget is exhausted')
                continue
        return {
            'provider': policy.provider,
            'model': policy.model,
            'protocol': policy.protocol,
            'policy_id': policy.id,
            'policy_key': policy.key,
            'policy_version': policy.version,
            'reason': f'Approved by data permissions, required capabilities, budget and preference.',
            'reasons': reasons,
        }
    return {
        'provider': None,
        'model': None,
        'protocol': None,
        'policy_id': None,
        'policy_key': None,
        'policy_version': None,
        'reason': 'No enabled tested route passed the resolution checks.',
        'reasons': reasons,
    }


def _period_spend(db, column: str) -> int:
    now = _utcnow()
    if column == 'daily':
        prefix = now.strftime('%Y-%m-%d')
    else:
        prefix = now.strftime('%Y-%m')
    rows = db.scalars(select(ModelSpendingLedger).where(
        ModelSpendingLedger.status.in_(('reserved', 'reconciled', 'unresolved'))
    ))
    total = 0
    for row in rows:
        stamp = row.reserved_at[:7] if column == 'monthly' else row.reserved_at[:10]
        if stamp == prefix:
            total += row.actual_micro_usd or row.estimated_micro_usd
    return total


def _ceiling_exhausted(db, ceiling: SpendingCeiling, estimated_micro_usd: int) -> bool:
    if ceiling.daily_micro_usd is not None:
        if _period_spend(db, 'daily') + estimated_micro_usd > ceiling.daily_micro_usd:
            return True
    if ceiling.monthly_micro_usd is not None:
        if _period_spend(db, 'monthly') + estimated_micro_usd > ceiling.monthly_micro_usd:
            return True
    return False


def estimate_micro_usd(policy: ModelRoutingPolicy | None, input_tokens: int, output_tokens: int) -> int:
    if policy is None:
        return 0
    price = policy_json(policy.estimated_price)
    input_usd = price.get('input_usd_per_1k')
    output_usd = price.get('output_usd_per_1k')
    if input_usd is None or output_usd is None:
        return 0
    try:
        cost = (float(input_usd) * input_tokens / 1000 + float(output_usd) * output_tokens / 1000)
        return int(round(cost * 1_000_000))
    except (TypeError, ValueError):
        return 0


def _commit_with_retry(db, attempts: int = 20):
    for attempt in range(attempts):
        try:
            db.commit()
            return
        except OperationalError as exc:
            db.rollback()
            if 'locked' not in str(exc).lower() or attempt == attempts - 1:
                raise
            time.sleep(0.05)


def _serialized_reserve(func):
    def wrapper(*args, **kwargs):
        with _spending_lock:
            return func(*args, **kwargs)
    return wrapper


@_serialized_reserve
def reserve_attempt(db, attempt_key: str, context: dict[str, Any], provider: str,
                    model: str, estimated_micro_usd: int, policy_id: int | None = None) -> dict[str, Any]:
    existing = db.scalar(select(ModelSpendingLedger).where(ModelSpendingLedger.attempt_key == attempt_key))
    if existing:
        return {'attempt_key': attempt_key, 'status': existing.status, 'estimated_micro_usd': existing.estimated_micro_usd}
    ceiling = db.get(SpendingCeiling, 1)
    policy = db.get(ModelRoutingPolicy, policy_id) if policy_id is not None else None
    price = policy_json(policy.estimated_price) if policy else {}
    known = bool(price.get('input_usd_per_1k') is not None and price.get('output_usd_per_1k') is not None)
    if ceiling and ceiling.hard and not known:
        ledger = ModelSpendingLedger(
            attempt_key=attempt_key, operation=context['operation'], department=context.get('department'),
            candidate_id=context.get('candidate_id'), assessment_id=context.get('assessment_id'),
            provider=provider, model=model, estimated_micro_usd=0, status='blocked',
            unresolved_reason='Hard spending ceiling is active but this route has unknown versioned prices.',
        )
        db.add(ledger)
        _commit_with_retry(db)
        raise RoutingError('pricing_unknown', 'This paid route is blocked because hard spending limits apply and pricing is unknown.')
    if ceiling and ceiling.hard and _ceiling_exhausted(db, ceiling, estimated_micro_usd):
        ledger = ModelSpendingLedger(
            attempt_key=attempt_key, operation=context['operation'], department=context.get('department'),
            candidate_id=context.get('candidate_id'), assessment_id=context.get('assessment_id'),
            provider=provider, model=model, estimated_micro_usd=estimated_micro_usd, status='blocked',
            unresolved_reason='Daily or monthly spending ceiling was exhausted before the attempt.',
        )
        db.add(ledger)
        _commit_with_retry(db)
        raise RoutingError('budget_exhausted', 'The daily or monthly spending ceiling is exhausted; no paid attempt was started.')
    ledger = ModelSpendingLedger(
        attempt_key=attempt_key, operation=context['operation'], department=context.get('department'),
        candidate_id=context.get('candidate_id'), assessment_id=context.get('assessment_id'),
        provider=provider, model=model, estimated_micro_usd=estimated_micro_usd, status='reserved',
    )
    db.add(ledger)
    _commit_with_retry(db)
    return {'attempt_key': attempt_key, 'status': 'reserved', 'estimated_micro_usd': estimated_micro_usd}


def reconcile_attempt(db, attempt_key: str, policy_id: int | None, usage: dict[str, int],
                      status: str = 'success', error_code: str | None = None,
                      operation: str = '', department: str | None = None,
                      provider: str = '', model: str = '', latency_ms: int = 0) -> None:
    ledger = db.scalar(select(ModelSpendingLedger).where(ModelSpendingLedger.attempt_key == attempt_key))
    if ledger and ledger.status not in ('reconciled', 'blocked'):
        policy = db.get(ModelRoutingPolicy, policy_id) if policy_id is not None else None
        input_tokens = usage.get('input_tokens', 0)
        cached = usage.get('cached_input_tokens', 0)
        output_tokens = usage.get('output_tokens', 0)
        actual = 0
        if status == 'success' and usage:
            if policy:
                actual = estimate_micro_usd(policy, input_tokens, output_tokens)
            ledger.status = 'reconciled'
        else:
            ledger.status = 'unresolved'
            ledger.unresolved_reason = error_code or 'Provider usage was not returned.'
        ledger.actual_micro_usd = actual
        ledger.input_tokens = input_tokens
        ledger.cached_input_tokens = cached
        ledger.output_tokens = output_tokens
        ledger.resolved_at = _utcnow().isoformat()
    usage_row = db.scalar(select(ModelUsage).where(ModelUsage.attempt_key == attempt_key))
    if usage_row is None:
        db.add(ModelUsage(
            attempt_key=attempt_key, provider=provider, model=model, operation=operation,
            department=department, status=status, error_code=error_code,
            input_tokens=usage.get('input_tokens', 0),
            cached_input_tokens=usage.get('cached_input_tokens', 0),
            output_tokens=usage.get('output_tokens', 0),
            total_tokens=usage.get('total_tokens', 0),
            latency_ms=max(0, latency_ms),
        ))
    _commit_with_retry(db)


def update_ceiling(daily_usd: float | None, monthly_usd: float | None, hard: bool) -> dict[str, Any]:
    with SessionLocal() as db:
        ceiling = db.get(SpendingCeiling, 1)
        if ceiling is None:
            ceiling = SpendingCeiling(id=1)
            db.add(ceiling)
        ceiling.daily_micro_usd = _micro(daily_usd)
        ceiling.monthly_micro_usd = _micro(monthly_usd)
        ceiling.hard = bool(hard)
        ceiling.updated_at = _utcnow().isoformat()
        _commit_with_retry(db)
        db.refresh(ceiling)
        return {
            'daily_usd': (ceiling.daily_micro_usd or 0) / 1_000_000 if ceiling.daily_micro_usd is not None else None,
            'monthly_usd': (ceiling.monthly_micro_usd or 0) / 1_000_000 if ceiling.monthly_micro_usd is not None else None,
            'hard': ceiling.hard,
        }


def switch_policy(db, policy_id: int, enabled: bool, reason: str,
                  model: str | None = None, provider: str | None = None,
                  protocol: str | None = None, capabilities: list[str] | None = None,
                  data_permissions: dict[str, bool] | None = None,
                  estimated_price: dict[str, float] | None = None) -> ModelRoutingPolicy:
    policy = db.get(ModelRoutingPolicy, policy_id)
    if policy is None:
        raise RoutingError('policy_not_found', 'Routing policy not found.')
    if enabled and policy.provider == 'none':
        raise RoutingError('unassigned_policy', 'Planned policies cannot be enabled until a tested adapter and handler are assigned.')
    snapshot = {
        'key': policy.key, 'version': policy.version, 'operation': policy.operation,
        'department': policy.department, 'provider': policy.provider, 'model': policy.model,
        'protocol': policy.protocol, 'capabilities': policy_list(policy.capabilities),
        'data_permissions': policy_json(policy.data_permissions),
        'estimated_price': policy_json(policy.estimated_price),
        'preference': policy.preference, 'enabled': policy.enabled, 'active': policy.active,
        'reason': policy.reason,
    }
    db.add(ModelPolicyHistory(policy_id=policy.id, version=policy.version,
                              snapshot=json.dumps(snapshot), action='edit'))
    if model is not None:
        policy.model = model.strip()
    if provider is not None:
        policy.provider = provider.strip()
    if protocol is not None:
        policy.protocol = protocol.strip()
    if capabilities is not None:
        policy.capabilities = json.dumps(capabilities)
    if data_permissions is not None:
        policy.data_permissions = json.dumps(data_permissions)
    if estimated_price is not None:
        policy.estimated_price = json.dumps(estimated_price)
    parts = policy.version.rsplit('-', 1)
    number = int(parts[-1]) + 1 if parts[-1].isdigit() else 2
    prefix = policy.version.rsplit('-', 1)[0] if '-' in policy.version else policy.version
    policy.version = f'{prefix}-{number}'
    policy.enabled = bool(enabled)
    policy.active = bool(enabled)
    policy.reason = reason
    _commit_with_retry(db)
    db.refresh(policy)
    return policy


def rollback_policy(db, policy_id: int, history_id: int) -> ModelRoutingPolicy:
    policy = db.get(ModelRoutingPolicy, policy_id)
    history = db.get(ModelPolicyHistory, history_id)
    if policy is None or history is None or history.policy_id != policy.id:
        raise RoutingError('rollback_not_found', 'Policy or history entry not found.')
    snapshot = policy_json(history.snapshot)
    policy.model = snapshot['model']
    policy.provider = snapshot['provider']
    policy.protocol = snapshot['protocol']
    policy.capabilities = json.dumps(snapshot['capabilities'])
    policy.data_permissions = json.dumps(snapshot['data_permissions'])
    policy.estimated_price = json.dumps(snapshot['estimated_price'])
    policy.preference = snapshot['preference']
    policy.enabled = bool(snapshot['enabled'])
    policy.active = bool(snapshot['active'])
    policy.reason = snapshot['reason']
    parts = policy.version.rsplit('-', 1)
    number = int(parts[-1]) + 1 if parts[-1].isdigit() else 2
    prefix = policy.version.rsplit('-', 1)[0] if '-' in policy.version else policy.version
    policy.version = f'{prefix}-{number}'
    db.add(ModelPolicyHistory(policy_id=policy.id, version=policy.version,
                              snapshot=json.dumps(snapshot), action='rollback'))
    _commit_with_retry(db)
    db.refresh(policy)
    return policy


def policy_view(db) -> dict[str, Any]:
    policies = list(db.scalars(select(ModelRoutingPolicy).order_by(
        ModelRoutingPolicy.operation.asc(), ModelRoutingPolicy.preference.asc(), ModelRoutingPolicy.id.asc()
    )))
    history = list(db.scalars(select(ModelPolicyHistory).order_by(
        ModelPolicyHistory.created_at.desc(), ModelPolicyHistory.id.desc()
    ).limit(100)))
    usage = list(db.scalars(select(ModelUsage).order_by(
        ModelUsage.created_at.desc(), ModelUsage.id.desc()
    ).limit(100)))
    ledger = list(db.scalars(select(ModelSpendingLedger).order_by(
        ModelSpendingLedger.reserved_at.desc(), ModelSpendingLedger.id.desc()
    ).limit(100)))
    ceiling = db.get(SpendingCeiling, 1)
    local = local_status()
    return {
        'providers': [
            {'provider': 'ollama', **provider_readiness('ollama', local['model'], 'ollama-chat')},
            {'provider': 'openai', **provider_readiness(
                'openai',
                os.getenv('OPENAI_MODEL', 'gpt-4o'),
                'openai-chat-completions',
            )},
        ],
        'policies': [{
            'id': policy.id,
            'key': policy.key,
            'version': policy.version,
            'operation': policy.operation,
            'department': policy.department,
            'provider': policy.provider,
            'model': policy.model,
            'protocol': policy.protocol,
            'capabilities': policy_list(policy.capabilities),
            'data_permissions': policy_json(policy.data_permissions),
            'estimated_price': policy_json(policy.estimated_price),
            'preference': policy.preference,
            'enabled': policy.enabled,
            'active': policy.active,
            'reason': policy.reason,
        } for policy in policies],
        'history': [{
            'id': item.id,
            'policy_id': item.policy_id,
            'version': item.version,
            'snapshot': policy_json(item.snapshot),
            'action': item.action,
            'created_at': item.created_at,
        } for item in history],
        'ceiling': {
            'daily_usd': (ceiling.daily_micro_usd or 0) / 1_000_000 if ceiling and ceiling.daily_micro_usd is not None else None,
            'monthly_usd': (ceiling.monthly_micro_usd or 0) / 1_000_000 if ceiling and ceiling.monthly_micro_usd is not None else None,
            'hard': bool(ceiling.hard) if ceiling else False,
        },
        'usage': [{
            'attempt_key': item.attempt_key,
            'provider': item.provider,
            'model': item.model,
            'operation': item.operation,
            'department': item.department,
            'status': item.status,
            'error_code': item.error_code,
            'input_tokens': item.input_tokens,
            'cached_input_tokens': item.cached_input_tokens,
            'output_tokens': item.output_tokens,
            'total_tokens': item.total_tokens,
            'latency_ms': item.latency_ms,
            'created_at': item.created_at,
        } for item in usage],
        'spending': [{
            'attempt_key': item.attempt_key,
            'operation': item.operation,
            'department': item.department,
            'provider': item.provider,
            'model': item.model,
            'estimated_micro_usd': item.estimated_micro_usd,
            'actual_micro_usd': item.actual_micro_usd,
            'input_tokens': item.input_tokens,
            'cached_input_tokens': item.cached_input_tokens,
            'output_tokens': item.output_tokens,
            'status': item.status,
            'unresolved_reason': item.unresolved_reason,
            'reserved_at': item.reserved_at,
            'resolved_at': item.resolved_at,
        } for item in ledger],
        'budget_remaining': {
            'daily_micro_usd': (
                ceiling.daily_micro_usd - _period_spend(db, 'daily')
                if ceiling and ceiling.daily_micro_usd is not None
                else None
            ),
            'monthly_micro_usd': (
                ceiling.monthly_micro_usd - _period_spend(db, 'monthly')
                if ceiling and ceiling.monthly_micro_usd is not None
                else None
            ),
        },
        'excluded_costs': [
            'External web/page/tool execution costs',
            'Ollama local electricity and hardware',
            'Provider account minimums and taxes',
        ],
        'local_usage': {
            'status': local['status'],
            'model': local['model'],
            'note': 'Local extraction usage is reported separately and has no paid-model charge.',
        },
    }


def dry_run(db, operation: str, department: str | None) -> dict[str, Any]:
    privacy = data_policy()
    resolution = resolve_route(db, operation, department)
    field_names = [
        'candidate_id',
        'assessment_id',
        'profile_version',
        'authorized_facts',
        'evidence_excerpts',
        'department',
        'operation',
    ]
    return {
        'operation': operation,
        'department': department,
        'data_policy': privacy,
        'resolution': resolution,
        'fields_sent': field_names if privacy in ('cloud_authorized', 'hybrid') else [],
        'values_included': False,
        'synthetic_preview': True,
        'external_tools': privacy == 'cloud_authorized',
    }

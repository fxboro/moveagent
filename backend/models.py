from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, ForeignKey, Boolean, UniqueConstraint, CheckConstraint
from .database import Base

def now():
    return datetime.now(timezone.utc).isoformat()

class Candidate(Base):
    __tablename__ = 'candidates'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    raw_cv_text = Column(Text, nullable=False)
    language_level = Column(String, nullable=False)
    current_status = Column(String, default='queued', nullable=False)
    mode = Column(String, nullable=False)
    error = Column(Text)
    responsible_role = Column(String)
    due_at = Column(String)
    profile_version = Column(Integer, default=1, nullable=False)
    active_run_id = Column(Integer)
    created_at = Column(String, default=now)

class OpportunityScore(Base):
    __tablename__ = 'opportunity_scores'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), unique=True)
    direct_work = Column(Integer)
    masters_score = Column(Integer)
    bachelors_score = Column(Integer)
    ausbildung_score = Column(Integer)
    monetization_strategy = Column(Text)

class UniversityMatch(Base):
    __tablename__ = 'university_matches'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'))
    institution_name = Column(String)
    program_name = Column(String)
    tuition_fee_structure = Column(String)
    matching_rationale = Column(Text)
    source_url = Column(String)
    is_approved_by_human = Column(Boolean, default=False)

class GeneratedDossier(Base):
    __tablename__ = 'generated_dossiers'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'))
    run_id = Column(Integer, ForeignKey('research_runs.id'))
    document_type = Column(String)
    content = Column(Text)
    is_approved_by_human = Column(Boolean, default=False)

class AuditEvent(Base):
    __tablename__ = 'audit_events'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'))
    agent = Column(String)
    message = Column(Text)
    created_at = Column(String, default=now)

class RegulatoryCheck(Base):
    __tablename__ = 'regulatory_checks'
    id = Column(Integer, primary_key=True)
    institution_name = Column(String)
    source = Column(String)
    source_url = Column(String)
    status = Column(String)
    note = Column(Text)
    verified = Column(Boolean, default=False)
    checked_at = Column(String, default=now)


class ResearchRun(Base):
    __tablename__ = 'research_runs'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    version = Column(Integer, default=1, nullable=False)
    profile_version = Column(Integer, default=1, nullable=False)
    status = Column(String, default='queued', nullable=False)
    mode = Column(String)
    error = Column(Text)
    is_outdated = Column(Boolean, default=False, nullable=False)
    outdated_reason = Column(Text)
    superseded_by_run_id = Column(Integer)
    approved_profile_version = Column(Integer)
    stage = Column(String, default='plan', nullable=False)
    plan = Column(Text)
    proposals = Column(Text)
    verification = Column(Text)
    approved_ids = Column(Text)
    review_note = Column(Text)
    steps = Column(Integer, default=0, nullable=False)
    tokens = Column(Integer, default=0, nullable=False)
    elapsed_seconds = Column(Integer, default=0, nullable=False)
    created_at = Column(String, default=now)


class CandidateFact(Base):
    __tablename__ = 'candidate_facts'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    category = Column(String, nullable=False)
    label = Column(String, nullable=False)
    value = Column(Text)
    origin = Column(String, nullable=False)
    recorded_date = Column(String, default=now, nullable=False)
    verification_state = Column(String, default='unknown', nullable=False)
    source_quote = Column(Text)
    version = Column(Integer, default=1, nullable=False)
    supersedes_id = Column(Integer, ForeignKey('candidate_facts.id'))
    superseded_by_id = Column(Integer, ForeignKey('candidate_facts.id'))
    profile_version = Column(Integer, default=1, nullable=False)
    created_at = Column(String, default=now, nullable=False)


class CaseTimelineEvent(Base):
    __tablename__ = 'case_timeline'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    assessment_id = Column(Integer, ForeignKey('research_runs.id'))
    profile_version = Column(Integer, default=1, nullable=False)
    event_type = Column(String, nullable=False)
    actor = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    details = Column(Text)
    created_at = Column(String, default=now, nullable=False)


class CaseQuestion(Base):
    __tablename__ = 'case_questions'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    assessment_id = Column(Integer, ForeignKey('research_runs.id'))
    category = Column(String, nullable=False, default='education')
    question = Column(Text, nullable=False)
    status = Column(String, default='open', nullable=False)
    answer_text = Column(Text)
    linked_fact_id = Column(Integer, ForeignKey('candidate_facts.id'))
    answered_at = Column(String)
    created_at = Column(String, default=now, nullable=False)


class AgentCheckpoint(Base):
    __tablename__ = 'agent_checkpoints'
    __table_args__ = (UniqueConstraint('run_id', 'stage'),)
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False)
    stage = Column(String, nullable=False)
    messages = Column(Text, nullable=False)
    result = Column(Text)


class ModelRoutePin(Base):
    __tablename__ = 'model_route_pins'
    checkpoint_id = Column(Integer, ForeignKey('agent_checkpoints.id'), primary_key=True)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    protocol = Column(String, nullable=False)
    policy_version = Column(String, nullable=False)
    endpoint_fingerprint = Column(String, nullable=False)
    operation = Column(String, nullable=False)
    department = Column(String)
    candidate_id = Column(Integer, nullable=False)
    assessment_id = Column(Integer, nullable=False)
    profile_version = Column(Integer, nullable=False)
    assignment_id = Column(Integer)
    mode = Column(String, nullable=False)
    tool_permissions = Column(Text, nullable=False)


class SourceDocument(Base):
    __tablename__ = 'source_documents'
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False)
    url = Column(Text, nullable=False)
    title = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    content_hash = Column(String, nullable=False)
    retrieved_at = Column(String, default=now, nullable=False)
    method = Column(String, nullable=False)


class Evidence(Base):
    __tablename__ = 'evidence'
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False)
    document_id = Column(Integer, ForeignKey('source_documents.id'), nullable=False)
    claim = Column(Text, nullable=False)
    excerpt = Column(Text, nullable=False)
    created_at = Column(String, default=now)


class ToolExecution(Base):
    __tablename__ = 'tool_executions'
    __table_args__ = (UniqueConstraint('run_id', 'stage', 'call_id'),)
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False)
    stage = Column(String, nullable=False)
    call_id = Column(String, nullable=False)
    name = Column(String, nullable=False)
    arguments = Column(Text, nullable=False)
    result = Column(Text)
    created_at = Column(String, default=now)


class DepartmentAssignment(Base):
    __tablename__ = 'department_assignments'
    __table_args__ = (
        UniqueConstraint('assessment_id', 'department_id'),
        UniqueConstraint('business_key', 'department_id'),
        CheckConstraint(
            "(scope='candidate' AND candidate_id IS NOT NULL AND assessment_id IS NOT NULL "
            "AND profile_version IS NOT NULL AND business_key IS NULL) OR "
            "(scope='business' AND candidate_id IS NULL AND assessment_id IS NULL "
            "AND profile_version IS NULL AND business_key IS NOT NULL "
            "AND department_id='business_development' AND fact_ids='[]' AND evidence_ids='[]')",
            name='assignment_scope_boundary',
        ),
        CheckConstraint(
            "state IN ('queued','running','waiting_for_information','waiting_for_review',"
            "'blocked','failed','completed','cancelled')", name='assignment_state',
        ),
        CheckConstraint("mode IN ('demo','live')", name='assignment_mode'),
    )
    id = Column(Integer, primary_key=True)
    department_id = Column(String, nullable=False)
    scope = Column(String, default='candidate', nullable=False)
    business_key = Column(String)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), index=True)
    assessment_id = Column(Integer, ForeignKey('research_runs.id'), index=True)
    profile_version = Column(Integer)
    mode = Column(String, nullable=False)
    objective = Column(Text, nullable=False)
    fact_ids = Column(Text, default='[]', nullable=False)
    evidence_ids = Column(Text, default='[]', nullable=False)
    dependency_ids = Column(Text, default='[]', nullable=False)
    priority = Column(Integer, default=0, nullable=False)
    due_at = Column(String)
    budget = Column(Text, nullable=False)
    state = Column(String, default='queued', nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    lease_token = Column(String)
    lease_until = Column(String)
    result = Column(Text)
    blocker = Column(Text)
    next_action = Column(Text, nullable=False)
    created_at = Column(String, default=now, nullable=False)
    updated_at = Column(String, default=now, nullable=False)


class AssignmentEvent(Base):
    __tablename__ = 'assignment_events'
    id = Column(Integer, primary_key=True)
    assignment_id = Column(Integer, ForeignKey('department_assignments.id'), nullable=False, index=True)
    actor = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    from_state = Column(String)
    to_state = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    created_at = Column(String, default=now, nullable=False)


class DispatchControl(Base):
    __tablename__ = 'dispatch_control'
    id = Column(Integer, primary_key=True)
    paused = Column(Boolean, default=False, nullable=False)
    lease_token = Column(String)
    lease_until = Column(String)


class IntakeBrief(Base):
    __tablename__ = 'intake_briefs'
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    assessment_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False, unique=True)
    profile_version = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(String, default=now, nullable=False)


class FactProposal(Base):
    __tablename__ = 'fact_proposals'
    __table_args__ = (
        UniqueConstraint('assessment_id', 'proposal_key'),
        CheckConstraint("status IN ('pending','accepted','rejected')", name='proposal_status'),
    )
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    assessment_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False)
    profile_version = Column(Integer, nullable=False)
    proposal_key = Column(String, nullable=False)
    category = Column(String, nullable=False)
    label = Column(String, nullable=False)
    value = Column(Text, nullable=False)
    document_ref = Column(String, nullable=False)
    source_quote = Column(Text, nullable=False)
    supersedes_fact_id = Column(Integer, ForeignKey('candidate_facts.id'))
    status = Column(String, default='pending', nullable=False)
    linked_fact_id = Column(Integer, ForeignKey('candidate_facts.id'))
    decided_at = Column(String)
    created_at = Column(String, default=now, nullable=False)


class IntakeRoute(Base):
    __tablename__ = 'intake_routes'
    __table_args__ = (
        UniqueConstraint('assessment_id', 'track'),
        CheckConstraint("state IN ('researchable','conditional','needs_refresh')", name='intake_route_state'),
    )
    id = Column(Integer, primary_key=True)
    candidate_id = Column(Integer, ForeignKey('candidates.id'), nullable=False, index=True)
    assessment_id = Column(Integer, ForeignKey('research_runs.id'), nullable=False)
    track = Column(String, nullable=False)
    priority = Column(String, nullable=False)
    rationale = Column(Text, nullable=False)
    sequencing = Column(Text, nullable=False)
    categories = Column(Text, nullable=False)
    fact_ids = Column(Text, nullable=False)
    question_ids = Column(Text, nullable=False)
    state = Column(String, nullable=False)
    invalidated_by_fact_id = Column(Integer, ForeignKey('candidate_facts.id'))
    invalidated_reason = Column(Text)
    reused_from_assessment_id = Column(Integer, ForeignKey('research_runs.id'))
    created_at = Column(String, default=now, nullable=False)


class ModelRoutingPolicy(Base):
    __tablename__ = 'model_routing_policies'
    __table_args__ = (
        UniqueConstraint('operation', 'department', 'version'),
        CheckConstraint("enabled IN (0,1)", name='routing_policy_enabled'),
        CheckConstraint("active IN (0,1)", name='routing_policy_active'),
    )
    id = Column(Integer, primary_key=True)
    key = Column(String, nullable=False)
    version = Column(String, nullable=False)
    operation = Column(String, nullable=False)
    department = Column(String)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    protocol = Column(String, nullable=False)
    capabilities = Column(Text, nullable=False, default='[]')
    data_permissions = Column(Text, nullable=False, default='{}')
    estimated_price = Column(Text, nullable=False, default='{}')
    preference = Column(Integer, nullable=False, default=100)
    enabled = Column(Boolean, nullable=False, default=False)
    active = Column(Boolean, nullable=False, default=False)
    reason = Column(Text, nullable=False)
    created_at = Column(String, default=now, nullable=False)


class ModelPolicyHistory(Base):
    __tablename__ = 'model_policy_history'
    id = Column(Integer, primary_key=True)
    policy_id = Column(Integer, ForeignKey('model_routing_policies.id'), nullable=False, index=True)
    version = Column(String, nullable=False)
    snapshot = Column(Text, nullable=False)
    action = Column(String, nullable=False)
    created_at = Column(String, default=now, nullable=False)


class SpendingCeiling(Base):
    __tablename__ = 'spending_ceilings'
    id = Column(Integer, primary_key=True)
    daily_micro_usd = Column(Integer)
    monthly_micro_usd = Column(Integer)
    hard = Column(Boolean, nullable=False, default=False)
    updated_at = Column(String, default=now, nullable=False)


class ModelSpendingLedger(Base):
    __tablename__ = 'model_spending_ledger'
    __table_args__ = (
        UniqueConstraint('attempt_key'),
        CheckConstraint("status IN ('reserved','reconciled','blocked','unresolved')",
                        name='spending_status'),
    )
    id = Column(Integer, primary_key=True)
    attempt_key = Column(String, nullable=False)
    operation = Column(String, nullable=False)
    department = Column(String)
    candidate_id = Column(Integer)
    assessment_id = Column(Integer)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    estimated_micro_usd = Column(Integer, nullable=False, default=0)
    actual_micro_usd = Column(Integer, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=False, default=0)
    cached_input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default='reserved')
    unresolved_reason = Column(Text)
    reserved_at = Column(String, default=now, nullable=False)
    resolved_at = Column(String)


class ModelUsage(Base):
    __tablename__ = 'model_usage'
    __table_args__ = (UniqueConstraint('attempt_key'),)
    id = Column(Integer, primary_key=True)
    attempt_key = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    operation = Column(String, nullable=False)
    department = Column(String)
    status = Column(String, nullable=False)
    error_code = Column(String)
    input_tokens = Column(Integer, nullable=False, default=0)
    cached_input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    latency_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(String, default=now, nullable=False)

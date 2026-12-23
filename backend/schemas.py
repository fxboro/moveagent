from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class HealthView(StrictModel):
    status: Literal['ok']
    mode: Literal['demo', 'live']
    model: str
    model_readiness: Literal['demo', 'ready', 'missing_credentials', 'blocked', 'configuration_error']
    privacy_policy: Literal['local_only', 'cloud_authorized', 'hybrid'] = 'cloud_authorized'
    local_inference: dict = Field(default_factory=dict)

class DispatchRequest(StrictModel):
    action: Literal['pause', 'resume']

class AssignmentActionRequest(StrictModel):
    action: Literal['retry', 'resume', 'cancel']

class PolicyEditRequest(StrictModel):
    enabled: bool
    reason: str = Field(min_length=3)
    model: str | None = None
    provider: str | None = None
    protocol: str | None = None
    capabilities: list[str] | None = None
    data_permissions: dict[str, bool] | None = None
    estimated_price: dict[str, float] | None = None

class PolicyRollbackRequest(StrictModel):
    history_id: int

class SpendingCeilingRequest(StrictModel):
    daily_usd: float | None = None
    monthly_usd: float | None = None
    hard: bool = False

class DryRunRequest(StrictModel):
    operation: str
    department: str | None = None

AssignmentState = Literal[
    'queued', 'running', 'waiting_for_information', 'waiting_for_review',
    'blocked', 'failed', 'completed', 'cancelled',
]

class AssignmentBudget(StrictModel):
    max_steps: int
    max_tokens: int
    max_seconds: int

class AssignmentView(StrictModel):
    id: int
    department_id: str
    owner: str
    scope: Literal['candidate', 'business']
    business_key: str | None
    candidate_id: int | None
    assessment_id: int | None
    profile_version: int | None
    mode: Literal['demo', 'live']
    objective: str
    fact_ids: list[int]
    evidence_ids: list[int]
    dependency_ids: list[int]
    priority: int
    due_at: str | None
    budget: AssignmentBudget
    state: AssignmentState
    attempts: int
    max_attempts: int
    result: dict | None
    blocker: str | None
    next_action: str
    created_at: str
    updated_at: str
    can_retry: bool
    can_resume: bool

class DepartmentRole(StrictModel):
    id: str
    name: str
    mission: str
    inputs: list[str]
    allowed_tools: list[str]
    output_contract: str
    human_decision_boundary: str
    success_measure: str
    enabled: bool
    implementation: Literal['operational', 'planned']
    handler: Literal['intake', 'research', 'verify'] | None
    accountable_to: str

class DepartmentSummary(DepartmentRole):
    active_count: int
    blocked_count: int
    oldest_pending_at: str | None
    last_outcome: AssignmentState | None

class DispatchView(StrictModel):
    paused: bool
    worker_active: bool
    max_workers: int
    max_claims_per_wake: int

class DepartmentRegistry(StrictModel):
    departments: list[DepartmentSummary] = Field(min_length=9, max_length=9)
    dispatch: DispatchView

class AssignmentEventView(StrictModel):
    id: int
    assignment_id: int
    actor: str
    event_type: str
    from_state: AssignmentState | None
    to_state: AssignmentState
    summary: str
    created_at: str

class DepartmentDetail(StrictModel):
    department: DepartmentRole
    assignments: list[AssignmentView]
    events: list[AssignmentEventView]

class CandidateCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    raw_cv_text: str = Field(min_length=30, max_length=30000)
    language_level: Literal['None', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2'] = 'None'
    workflow: Literal['research', 'legacy'] = 'research'

class Scores(StrictModel):
    direct_work_score: int = Field(ge=0, le=100)
    masters_placement_score: int = Field(ge=0, le=100)
    bachelors_placement_score: int = Field(ge=0, le=100)
    ausbildung_placement_score: int = Field(ge=0, le=100)
    strategic_monetization_flag: str = Field(min_length=1, max_length=3000)

class Match(StrictModel):
    institution_name: str
    program_name: str
    tuition_fee_structure: str
    matching_rationale: str
    source_url: str

class Matches(StrictModel):
    matches: list[Match] = Field(min_length=10, max_length=10)

class Dossier(StrictModel):
    motivation_letter: str = Field(min_length=50, max_length=12000)
    cover_letter: str = Field(min_length=50, max_length=12000)
    email_draft: str = Field(min_length=30, max_length=6000)

class Approval(StrictModel):
    approved_ids: list[int] = Field(min_length=10, max_length=10)

class CheckRequest(StrictModel):
    institution_name: str = Field(default='Not specified', min_length=1, max_length=200)
    source: Literal['anabin', 'migration', 'zab'] = 'anabin'


Track = Literal['masters', 'bachelors', 'ausbildung', 'skilled_work', 'opportunity_card', 'blue_card']


class TrackRecommendation(StrictModel):
    track: Track
    rationale: str = Field(min_length=10, max_length=2500)
    priority: Literal['primary', 'complementary', 'alternative']
    prerequisites_to_check: list[str] = Field(min_length=1, max_length=12)


class RoutePlan(StrictModel):
    scores: Scores
    recommendations: list[TrackRecommendation] = Field(min_length=1, max_length=6)
    combination_strategy: str = Field(min_length=10, max_length=3000)
    missing_profile_information: list[str] = Field(max_length=20)


class Requirement(StrictModel):
    claim: str = Field(min_length=10, max_length=1500)
    evidence_ids: list[int] = Field(min_length=1, max_length=6)
    candidate_fact: str = Field(max_length=1500, description='Exact substring from CV, or empty if missing. Never infer equivalence.')
    assessment: Literal['potential_match', 'gap', 'unknown']


class EvidenceBackedValue(StrictModel):
    value: str | None = Field(default=None, max_length=1500)
    evidence_ids: list[int] = Field(default_factory=list, max_length=6)

    @model_validator(mode='after')
    def require_sources_for_known_value(self):
        if self.value and not self.evidence_ids:
            raise ValueError('A sourced programme value requires at least one evidence ID')
        return self


class ProgrammeCitation(StrictModel):
    evidence_id: int
    claim: str
    excerpt: str
    title: str
    url: str
    retrieved_at: str
    method: Literal['http', 'browser']


class TrackUnavailability(StrictModel):
    track: Track
    reason: str = Field(min_length=10, max_length=1000)


class ProgrammeDetails(StrictModel):
    institution: EvidenceBackedValue
    degree: EvidenceBackedValue
    intake: EvidenceBackedValue
    application_channel: EvidenceBackedValue
    subject_requirements: list[EvidenceBackedValue] = Field(max_length=3)
    credit_requirements: list[EvidenceBackedValue] = Field(max_length=3)
    credit_equivalence: EvidenceBackedValue
    language_requirements: list[EvidenceBackedValue] = Field(max_length=3)
    fees: list[EvidenceBackedValue] = Field(max_length=3)
    deadlines: list[EvidenceBackedValue] = Field(max_length=3)
    candidate_evidence: list[str] = Field(max_length=12)
    gaps: list[str] = Field(max_length=20)
    next_action: str = Field(min_length=5, max_length=1000)
    citations: list[ProgrammeCitation] = Field(default_factory=list, max_length=114)


class RouteOption(StrictModel):
    id: str = Field(pattern=r'^[a-z0-9_-]{1,60}$')
    track: Track
    title: str = Field(min_length=3, max_length=250)
    institution_or_authority: str = Field(min_length=2, max_length=250)
    rationale: str = Field(min_length=10, max_length=2500)
    requirements: list[Requirement] = Field(min_length=1, max_length=32)
    next_steps: list[str] = Field(min_length=1, max_length=12)
    unresolved_questions: list[str] = Field(max_length=15)
    programme: ProgrammeDetails | None = None


class UniversityProgrammeOption(StrictModel):
    id: str = Field(pattern=r'^[a-z0-9_-]{1,60}$')
    track: Literal['masters', 'bachelors']
    title: str = Field(min_length=3, max_length=250)
    institution_or_authority: str = Field(min_length=2, max_length=250)
    rationale: str = Field(min_length=10, max_length=2500)
    requirements: list[Requirement] = Field(min_length=1, max_length=32)
    next_steps: list[str] = Field(min_length=1, max_length=12)
    unresolved_questions: list[str] = Field(max_length=15)
    programme: ProgrammeDetails


class UniversityProgrammeResearchProposal(StrictModel):
    options: list[UniversityProgrammeOption] = Field(max_length=10)
    unavailable_tracks: list[Literal['masters', 'bachelors']] = Field(max_length=2)
    unavailable_reasons: list[TrackUnavailability] = Field(max_length=2)
    limitations: list[str] = Field(max_length=20)

    @model_validator(mode='after')
    def explain_unavailable_tracks(self):
        explanations = [item.track for item in self.unavailable_reasons]
        if set(explanations) != set(self.unavailable_tracks) or len(explanations) != len(set(explanations)):
            raise ValueError('Every unavailable academic track requires exactly one explanation')
        return self


class ResearchProposal(StrictModel):
    options: list[RouteOption] = Field(max_length=10)
    unavailable_tracks: list[Track] = Field(max_length=6)
    unavailable_reasons: list[TrackUnavailability] = Field(default_factory=list, max_length=6)
    limitations: list[str] = Field(max_length=20)


class ClaimReview(StrictModel):
    option_id: str
    requirement_index: int = Field(ge=0, le=31)
    verdict: Literal['supported', 'unsupported', 'contradictory']
    reason: str = Field(min_length=5, max_length=2000)


class VerificationReport(StrictModel):
    reviews: list[ClaimReview] = Field(max_length=320)
    limitations: list[str] = Field(max_length=20)


class ResearchApproval(StrictModel):
    option_ids: list[str] = Field(min_length=1, max_length=10)
    acknowledge_uncertainty: bool
    review_note: str = Field(min_length=10, max_length=3000)
    assessment_id: int | None = None
    profile_version: int | None = None


FactCategory = Literal[
    'education',
    'subject_credits',
    'experience',
    'languages',
    'career_goals',
    'location_preferences',
    'funding',
    'offer_details',
]
FactOrigin = Literal[
    'cv_intake',
    'candidate_statement',
    'consultant_note',
    'verified_document',
    'question_answer',
]
VerificationState = Literal['unknown', 'self_reported', 'verified_document']


class CandidateFactCreate(StrictModel):
    category: FactCategory
    label: str = Field(min_length=2, max_length=160)
    value: str | None = Field(default=None, max_length=2000)
    origin: FactOrigin = 'consultant_note'
    recorded_date: str | None = Field(default=None, max_length=64)
    verification_state: VerificationState = 'self_reported'
    source_quote: str | None = Field(default=None, max_length=2000)

    @model_validator(mode='after')
    def validate_verification_boundary(self):
        cleaned_value = (self.value or '').strip() or None
        cleaned_quote = (self.source_quote or '').strip() or None
        self.value = cleaned_value
        self.source_quote = cleaned_quote
        self.label = self.label.strip()
        if not self.label:
            raise ValueError('Fact label cannot be blank')
        if cleaned_value is None:
            if self.verification_state != 'unknown':
                raise ValueError('Facts without a value must use verification_state="unknown"')
        else:
            if self.verification_state == 'unknown':
                raise ValueError('Unknown facts cannot carry a non-empty value; clear the value or mark self_reported')
        if self.verification_state == 'verified_document':
            if self.origin != 'verified_document':
                raise ValueError('Self-reported or consultant origins cannot be marked verified_document')
            if not cleaned_quote or len(cleaned_quote) < 3:
                raise ValueError('Verified documents require an exact source quote or citation')
        return self


class QuestionAnswerRequest(StrictModel):
    answer_text: str | None = Field(default=None, max_length=2000)
    mark_unknown: bool = False
    category: FactCategory | None = None
    label: str | None = Field(default=None, max_length=160)
    origin: FactOrigin = 'question_answer'
    recorded_date: str | None = Field(default=None, max_length=64)
    verification_state: VerificationState = 'self_reported'
    source_quote: str | None = Field(default=None, max_length=2000)
    supersedes_fact_id: int | None = None

    @model_validator(mode='after')
    def validate_answer_boundary(self):
        cleaned_answer = (self.answer_text or '').strip() or None
        cleaned_quote = (self.source_quote or '').strip() or None
        self.answer_text = cleaned_answer
        self.source_quote = cleaned_quote
        if self.mark_unknown:
            self.verification_state = 'unknown'
            self.answer_text = None
        elif not cleaned_answer:
            raise ValueError('Provide an answer or mark the fact as unknown')
        elif self.verification_state == 'unknown':
            raise ValueError('A provided answer cannot have verification_state="unknown"')
        if self.verification_state == 'verified_document':
            if self.origin != 'verified_document':
                raise ValueError('Verified document answers must have origin="verified_document"')
            if not cleaned_quote or len(cleaned_quote) < 3:
                raise ValueError('Verified document answers require an exact source quote or citation')
        return self


class ReassessRequest(StrictModel):
    reason: str | None = Field(default=None, max_length=500)
    expected_profile_version: int | None = None


class CaseDocumentArgs(StrictModel):
    document_ref: str = Field(max_length=80, description='cv or fact:<authorized fact ID>. No paths or URLs.')


class ProposedFactArgs(StrictModel):
    category: FactCategory
    label: str = Field(min_length=2, max_length=160)
    value: str = Field(min_length=1, max_length=2000)
    document_ref: str = Field(max_length=80)
    source_quote: str = Field(min_length=3, max_length=2000)
    supersedes_fact_id: int | None = None


class LocalExtractedFact(StrictModel):
    category: Literal['education', 'subject_credits', 'experience', 'languages']
    label: str = Field(min_length=2, max_length=160)
    value: str = Field(min_length=1, max_length=2000)
    source_quote: str = Field(min_length=3, max_length=2000)
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    confidence: Literal['high', 'medium', 'low']


class LocalExtractionResult(StrictModel):
    facts: list[LocalExtractedFact] = Field(max_length=20)
    chunks: int = Field(ge=1)
    processed_chunks: int = Field(ge=0)
    incomplete: bool
    limitations: list[str] = Field(max_length=20)


class IntakeInterest(CaseDocumentArgs):
    track: Track
    source_quote: str = Field(min_length=3, max_length=1000)


class IntakeConflict(StrictModel):
    fact_ids: list[int] = Field(min_length=1, max_length=8)
    proposal_ids: list[int] = Field(default_factory=list, max_length=8)
    reason: str = Field(min_length=10, max_length=600)
    affected_tracks: list[Track] = Field(min_length=1, max_length=6)


class IntakeQuestion(StrictModel):
    category: FactCategory
    question: str = Field(min_length=10, max_length=600)
    affected_tracks: list[Track] = Field(max_length=6)
    decision_impact: str = Field(min_length=10, max_length=600)


class IntakeAnalysis(StrictModel):
    interests: list[IntakeInterest] = Field(max_length=6)
    conflicts: list[IntakeConflict] = Field(max_length=12)
    questions: list[IntakeQuestion] = Field(max_length=12)
    limitations: list[str] = Field(max_length=10)


class ProposalDecision(StrictModel):
    action: Literal['accept', 'reject']
    expected_profile_version: int = Field(ge=1)


class ProposalView(StrictModel):
    id: int
    category: FactCategory
    label: str
    value: str
    document_ref: str
    source_quote: str
    supersedes_fact_id: int | None
    status: Literal['pending', 'accepted', 'rejected']
    linked_fact_id: int | None
    profile_version: int
    created_at: str
    decided_at: str | None


class IntakeRouteView(StrictModel):
    id: int
    track: Track
    priority: Literal['primary', 'complementary', 'alternative']
    rationale: str
    sequencing: str
    categories: list[FactCategory]
    fact_ids: list[int]
    question_ids: list[int]
    state: Literal['researchable', 'conditional', 'needs_refresh']
    invalidated_by_fact_id: int | None
    invalidated_reason: str | None
    reused_from_assessment_id: int | None


class IntakeBriefItem(StrictModel):
    fact_id: int | None
    proposal_id: int | None
    label: str
    value: str | None
    verification_state: Literal['unknown', 'self_reported', 'verified_document', 'proposed_statement']
    document_ref: str
    source_quote: str | None
    origin: FactOrigin
    version: int


class BriefQuestion(IntakeQuestion):
    question_id: int | None = None


class IntakeBriefView(StrictModel):
    id: int
    profile_version: int
    created_at: str
    is_outdated: bool
    sections: dict[FactCategory, list[IntakeBriefItem]]
    interests: list[IntakeInterest]
    conflicts: list[IntakeConflict]
    questions: list[BriefQuestion]
    limitations: list[str]
    note: str


class IntelligenceView(StrictModel):
    candidate_id: int
    assessment_id: int | None
    profile_version: int
    brief: IntakeBriefView | None
    proposals: list[ProposalView]
    routes: list[IntakeRouteView]


class ProposalDecisionView(StrictModel):
    proposal_id: int
    status: Literal['accepted', 'rejected']
    fact_id: int | None
    profile_version: int


CaseQueue = Literal['my_decisions', 'missing_information', 'agents_working', 'failed_jobs', 'drafts_ready']
CaseIssueCode = Literal['missing_candidate_fact', 'missing_source', 'expired_evidence', 'demo_limitation', 'technical_failure']
CaseAction = Literal['review_research', 'review_legacy', 'refresh_research', 'retry', 'monitor', 'open_drafts']


class CaseIssue(StrictModel):
    code: CaseIssueCode
    detail: str = Field(min_length=1, max_length=3000)


class InboxQuestion(StrictModel):
    id: int
    category: FactCategory
    question: str


class CaseSummary(StrictModel):
    id: int
    name: str
    workflow: Literal['research', 'legacy']
    mode: Literal['demo', 'live']
    status: str
    queue: CaseQueue
    recommended_tracks: list[str]
    responsible_role: str | None
    blocker: str
    issues: list[CaseIssue]
    last_activity: str
    next_action: str
    action: CaseAction
    due_at: str | None
    profile_version: int = 1
    active_assessment_id: int | None = None
    assessment_version: int | None = None
    is_outdated: bool = False
    open_questions: list[InboxQuestion] = Field(default_factory=list)


class CaseCounts(StrictModel):
    my_decisions: int
    missing_information: int
    agents_working: int
    failed_jobs: int
    drafts_ready: int


class CaseInbox(StrictModel):
    mode: str
    cases: list[CaseSummary]
    counts: CaseCounts
    checks: list[dict]

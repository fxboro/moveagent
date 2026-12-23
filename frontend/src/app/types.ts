export type Match = { id: number; institution_name: string; program_name: string; tuition_fee_structure: string; matching_rationale: string; source_url: string; is_approved_by_human: boolean };
export type Scores = { direct_work: number; masters_score: number; bachelors_score: number; ausbildung_score: number; monetization_strategy: string };
export type FactCategory = 'education' | 'subject_credits' | 'experience' | 'languages' | 'career_goals' | 'location_preferences' | 'funding' | 'offer_details';
export type FactOrigin = 'cv_intake' | 'candidate_statement' | 'consultant_note' | 'verified_document' | 'question_answer';
export type VerificationState = 'unknown' | 'self_reported' | 'verified_document';
export type CandidateFact = {
  id: number; candidate_id: number; category: FactCategory; label: string; value: string | null;
  origin: FactOrigin; recorded_date: string; verification_state: VerificationState; source_quote: string | null;
  version: number; supersedes_id: number | null; superseded_by_id: number | null; is_current: boolean;
  profile_version: number; created_at: string;
};
export type CaseTimelineEntry = {
  id: number; assessment_id: number | null; profile_version: number; event_type: string;
  actor: string; summary: string; details: Record<string, unknown> | null; created_at: string;
};
export type CaseQuestion = {
  id: number; candidate_id: number; assessment_id: number | null; category: FactCategory; question: string;
  status: 'open' | 'answered' | 'dismissed'; answer_text: string | null; linked_fact_id: number | null;
  answered_at: string | null; created_at: string;
};
export type CaseRecord = {
  candidate_id: number; profile_version: number; active_assessment_id: number | null;
  facts: CandidateFact[]; timeline: CaseTimelineEntry[]; questions: CaseQuestion[];
};
export type AssessmentSummary = {
  id: number; version: number; profile_version: number; status: string; stage: string; mode: string;
  is_active: boolean; is_outdated: boolean; outdated_reason: string | null; superseded_by_run_id: number | null;
  approved_ids: string[]; approved_profile_version: number | null; tracks: string[];
  option_count: number; eligible_count: number; created_at: string;
};
export type AssessmentComparison = {
  from_assessment: { id: number; version: number; profile_version: number; status: string; mode: string | null; is_outdated: boolean; approved_ids: string[]; created_at: string };
  to_assessment: { id: number; version: number; profile_version: number; status: string; mode: string | null; is_outdated: boolean; approved_ids: string[]; created_at: string };
  facts_changed: {
    fact_id: number; category: FactCategory; label: string; previous_value: string | null;
    previous_verification_state: VerificationState | null; new_value: string | null;
    new_verification_state: VerificationState; origin: FactOrigin; source_quote: string | null; profile_version: number;
  }[];
  tracks_added: string[]; tracks_removed: string[]; tracks_retained: string[];
  options_added: { id: string; title: string }[]; options_removed: { id: string; title: string }[];
  options_retained: { id: string; title: string }[];
  eligible_before: string[]; eligible_after: string[]; recheck_items: string[];
};
export type Candidate = {
  id: number; name: string; raw_cv_text: string; language_level: string; current_status: string;
  mode: string; error: string | null; profile_version?: number; active_run_id?: number | null; created_at: string;
};
export type Detail = Candidate & {
  research: Research | null;
  assessments: AssessmentSummary[];
  assessment_comparison: AssessmentComparison | null;
  case_record: CaseRecord;
  intelligence: Intelligence;
  triage_matrix: Scores | null;
  matches: Match[];
  dossiers: { id: number; document_type: string; content: string; run_id?: number | null }[];
  events: { id: number; agent: string; message: string; created_at: string }[];
};
export type IntakeQuestion = {
  category: FactCategory; question: string; affected_tracks: string[]; decision_impact: string; question_id?: number;
};
export type Intelligence = {
  candidate_id: number; assessment_id: number | null; profile_version: number;
  brief: {
    id: number; profile_version: number; is_outdated: boolean; created_at: string; note: string;
    sections: Record<FactCategory, {
      fact_id: number | null; proposal_id: number | null; label: string; value: string | null;
      verification_state: VerificationState | 'proposed_statement'; document_ref: string;
      source_quote: string | null; origin: string; version: number;
    }[]>;
    interests: { track: string; document_ref: string; source_quote: string }[];
    conflicts: { fact_ids: number[]; proposal_ids: number[]; reason: string; affected_tracks: string[] }[];
    questions: IntakeQuestion[]; limitations: string[];
  } | null;
  proposals: {
    id: number; category: FactCategory; label: string; value: string; document_ref: string; source_quote: string;
    supersedes_fact_id: number | null; status: 'pending' | 'accepted' | 'rejected'; linked_fact_id: number | null;
    profile_version: number; created_at: string; decided_at: string | null;
  }[];
  routes: {
    id: number; track: string; priority: string; rationale: string; sequencing: string;
    categories: FactCategory[]; fact_ids: number[]; question_ids: number[];
    state: 'researchable' | 'conditional' | 'needs_refresh'; invalidated_by_fact_id: number | null;
    invalidated_reason: string | null; reused_from_assessment_id: number | null;
  }[];
};
export type Research = {
  assessment_id: number; version: number; profile_version: number; status: string; mode: string;
  is_active: boolean; is_outdated: boolean; outdated_reason: string | null;
  superseded_by_run_id: number | null; approved_profile_version: number | null; created_at: string;
  stage: string;
  plan: { recommendations: { track: string; priority: string; rationale: string; prerequisites_to_check: string[] }[]; combination_strategy: string; missing_profile_information: string[] } | null;
  proposal: { options: { id: string; track: string; title: string; institution_or_authority: string; rationale: string; requirements: { claim: string; evidence_ids: number[]; candidate_fact: string; assessment: string }[]; next_steps: string[]; unresolved_questions: string[] }[]; unavailable_tracks: string[]; limitations: string[] } | null;
  verification: { eligible_option_ids: string[]; issues: Record<string, string[]>; reviews: { option_id: string; requirement_index: number; verdict: string; reason: string }[]; limitations: string[]; note: string } | null;
  evidence: { id: number; claim: string; excerpt: string; url: string; title: string; retrieved_at: string; content_hash: string; method: string }[];
  approved_ids: string[]; review_note: string | null; questions: string[];
  tools: { name: string; stage: string; created_at: string; status: string }[];
  budget: { steps: number; max_steps: number; tokens: number; max_tokens: number; elapsed_seconds: number; max_seconds: number };
};
export type Check = { id: number; source: string; source_url: string; institution_name: string; status: string; note: string; checked_at: string; verified: boolean };
export type Dashboard = { mode: string; candidates: Candidate[]; checks: Check[] };
export type CaseQueue = 'my_decisions' | 'missing_information' | 'agents_working' | 'failed_jobs' | 'drafts_ready';
export type CaseAction = 'review_research' | 'review_legacy' | 'refresh_research' | 'retry' | 'monitor' | 'open_drafts';
export type CaseIssue = { code: 'missing_candidate_fact' | 'missing_source' | 'expired_evidence' | 'demo_limitation' | 'technical_failure'; detail: string };
export type InboxQuestion = { id: number; category: FactCategory; question: string };
export type CaseSummary = {
  id: number; name: string; workflow: 'research' | 'legacy'; mode: 'demo' | 'live';
  status: string; queue: CaseQueue; recommended_tracks: string[]; responsible_role: string | null;
  blocker: string; issues: CaseIssue[]; last_activity: string; next_action: string;
  action: CaseAction; due_at: string | null;
  profile_version: number; active_assessment_id: number | null; assessment_version: number | null;
  is_outdated: boolean; open_questions: InboxQuestion[];
};
export type CaseCounts = Record<CaseQueue, number>;
export type CaseInbox = { mode: string; cases: CaseSummary[]; counts: CaseCounts; checks: Check[] };
export type PrivacyHealth = {
  status: 'ok';
  mode: 'demo' | 'live';
  model: string;
  model_readiness?: 'demo' | 'ready' | 'missing_credentials' | 'blocked' | 'configuration_error';
  privacy_policy?: 'local_only' | 'cloud_authorized' | 'hybrid';
  local_inference?: { status: 'available' | 'missing_model' | 'unavailable' | 'configuration_error'; model: string; setup: string };
};

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { ...options, headers: { 'Content-Type': 'application/json', ...options?.headers }, cache: 'no-store' });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${response.status}). Check your input or backend connection.`);
  }
  return response.json();
}

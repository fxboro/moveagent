'use client';
import { useId, useRef, useState } from 'react';
import { api, type Intelligence } from '../types';

const headings = {
  career_goals: 'Goals', education: 'Qualifications', subject_credits: 'Subject credits',
  experience: 'Experience', languages: 'Languages', funding: 'Funding',
  location_preferences: 'Location preferences', offer_details: 'Employment offer',
} as const;
const readable = (value: string) => value.replaceAll('_', ' ');

export default function IntakeBriefPanel({ data, isActive, onRefresh }: {
  data: Intelligence; isActive: boolean; onRefresh: () => Promise<void>;
}) {
  const uid = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const statusRef = useRef<HTMLParagraphElement>(null);
  const acting = useRef(false);

  async function decide(id: number, decision: 'accept' | 'reject') {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    setError('');
    try {
      await api(`/candidates/${data.candidate_id}/fact-proposals/${id}/decision`, {
        method: 'POST',
        body: JSON.stringify({ action: decision, expected_profile_version: data.profile_version }),
      });
      await onRefresh();
      setMessage(decision === 'accept'
        ? 'Statement accepted as self-reported. Review affected routes and request reassessment; no document was automatically verified.'
        : 'Proposal rejected. Original facts remain unchanged.');
      requestAnimationFrame(() => statusRef.current?.focus());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Proposal decision failed. No success is confirmed.');
    } finally {
      acting.current = false;
      setBusy(false);
    }
  }

  const brief = data.brief;
  return <section className="panel intake-brief" aria-labelledby={`${uid}-title`}>
    <div className="section-head">
      <div><span className="eyebrow">CANDIDATE INTELLIGENCE → CHIEF OF STAFF</span>
        <h2 id={`${uid}-title`}>Intake brief</h2></div>
    </div>
    <div className="record-body">
      <p ref={statusRef} tabIndex={-1} role="status">{message}</p>
      {error && <p className="memory-error" role="alert">{error}</p>}
      {!brief ? <p className="muted">No intake brief yet. New assessments enter Candidate Intelligence first; historical cases are not automatically dispatched.</p> : <>
        <p className="section-intro">Profile v{brief.profile_version}. {brief.note}</p>
        {brief.is_outdated && <p className="outdated-banner">Historical intake snapshot. Changed facts require a new brief; independent route research is retained when safe.</p>}
        <div className="intake-sections">
          {Object.entries(headings).map(([category, heading]) => {
            const items = brief.sections[category as keyof typeof headings];
            return <div key={category}><h3>{heading}</h3>
              {items.length ? <ul>{items.map((item, index) => <li key={`${item.fact_id}:${item.proposal_id}:${index}`}>
                <strong>{item.label}</strong>: {item.value ?? 'Unknown'}{' '}
                <span className={`verify-badge ${item.verification_state}`}>{readable(item.verification_state)}</span>
                <small>Reference {item.document_ref} · version {item.version}
                  {item.proposal_id !== null && ` · proposal ${item.proposal_id}`}</small>
                {item.source_quote && <blockquote className="fact-quote">{item.source_quote}</blockquote>}
              </li>)}</ul> : <p className="muted">Unknown / not supplied.</p>}
            </div>;
          })}
        </div>
        <h3>Chief&apos;s research sequence</h3>
        {data.routes.length ? <ul className="intake-routes">{data.routes.map(route => <li key={route.id}>
          <strong>{readable(route.track)} · {route.priority}</strong>
          <span className="verify-badge">{readable(route.state)}</span>
          <p>{route.rationale}</p><p>{route.sequencing}</p>
          <small>Depends on: {route.categories.map(readable).join(', ')}.
            {route.fact_ids.length > 0 && ` Facts ${route.fact_ids.join(', ')}.`}</small>
          {route.question_ids.length > 0 && <p>Director questions: {route.question_ids.join(', ')}. These do not block unrelated routes.</p>}
          {route.invalidated_reason && <p className="outdated-banner">{route.invalidated_reason}</p>}
          {route.reused_from_assessment_id !== null && <p>Research retained from assessment {route.reused_from_assessment_id}; original source dates preserved. Fresh QA and director approval required.</p>}
        </li>)}</ul> : <p className="muted">No justified research assignment yet. The director must clarify the next goal.</p>}
        <h3>Conflicting statements</h3>
        {brief.conflicts.length ? <ul>{brief.conflicts.map((item, i) => <li key={i}>
          {item.reason} Facts {item.fact_ids.join(', ')}. Affects {item.affected_tracks.map(readable).join(', ')}.
          {item.proposal_ids.length > 0 && ` Conflicting proposals ${item.proposal_ids.join(', ')}.`}
          No verified fact has been overwritten.
        </li>)}</ul> : <p className="muted">No conflicts recorded. This is not a completeness certification.</p>}
        <h3>Questions for the director</h3>
        {brief.questions.length ? <ul>{brief.questions.map((question, i) => <li key={i}>
          <strong>{question.question}</strong><p>{question.decision_impact}</p>
          <small>Affects: {question.affected_tracks.map(readable).join(', ') || 'initial route selection'}.
            Answer in Outstanding questions in the case record below. No message is sent.</small>
        </li>)}</ul> : <p className="muted">No route-changing questions recorded.</p>}
        <h3>Proposed facts — director review</h3>
        <p className="section-intro">Accepting records a candidate statement, never a verified document. Verified revisions use Correct fact in the case record.</p>
        {data.proposals.length ? <ul className="intake-proposals">{data.proposals.map(proposal => <li key={proposal.id}>
          <strong>{proposal.label}</strong><p>{proposal.value}</p>
          <blockquote className="fact-quote">{proposal.source_quote}</blockquote>
          <small>{proposal.document_ref} · {proposal.status}
            {proposal.supersedes_fact_id !== null && ` · proposes revision to fact ${proposal.supersedes_fact_id}`}</small>
          {proposal.status === 'pending' && <div className="record-actions">
            <button type="button" className="secondary" disabled={busy || !isActive}
              onClick={() => void decide(proposal.id, 'accept')} aria-label={`Accept statement: ${proposal.label}`}>Accept statement</button>
            <button type="button" className="secondary" disabled={busy || !isActive}
              onClick={() => void decide(proposal.id, 'reject')} aria-label={`Reject proposal: ${proposal.label}`}>Reject proposal</button>
          </div>}
        </li>)}</ul> : <p className="muted">No proposed facts. Existing verified facts remain authoritative.</p>}
        {!isActive && <p className="muted">Historical assessment: proposal decisions are disabled.</p>}
        {brief.limitations.length > 0 && <details><summary>Intake limitations</summary>
          <ul>{brief.limitations.map((item, i) => <li key={i}>{item}</li>)}</ul>
        </details>}
      </>}
    </div>
  </section>;
}

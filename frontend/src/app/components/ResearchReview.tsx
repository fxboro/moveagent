'use client';
import { useId, useRef, useState } from 'react';
import type { Research } from '../types';

const trackNames: Record<string, string> = { masters: 'Master’s degree', bachelors: 'Bachelor’s degree', ausbildung: 'Ausbildung', skilled_work: 'Skilled employment', opportunity_card: 'Opportunity Card', blue_card: 'EU Blue Card' };
const trackName = (value: string) => trackNames[value] || value;

export default function ResearchReview({ research, status, busy, onApprove, onReject, onRestart }: {
  research: Research; status: string; busy: boolean;
  onApprove: (ids: string[], note: string) => Promise<void>; onReject: () => Promise<void>; onRestart: () => Promise<void>;
}) {
  const id = useId();
  const [selected, setSelected] = useState<string[]>([]);
  const [note, setNote] = useState('');
  const [acknowledged, setAcknowledged] = useState(false);
  const [error, setError] = useState('');
  const errorRef = useRef<HTMLParagraphElement>(null);
  const unlocked = status === 'awaiting_approval' && research.is_active && !research.is_outdated;
  const eligible = research.verification?.eligible_option_ids ?? [];
  const chosen = selected.filter(value => eligible.includes(value));
  const options = research.proposal?.options ?? [];
  const active = ['queued', 'researching', 'verifying'].includes(status);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!chosen.length || note.trim().length < 10) {
      setError('Select at least one supported option and describe your review in at least 10 characters.');
      requestAnimationFrame(() => errorRef.current?.focus());
      return;
    }
    setError('');
    await onApprove(chosen, note.trim());
  }
  return <section className="panel research-panel">
    <div className="section-head">
      <div><span className="eyebrow">02 / ROUTE RESEARCH &amp; HUMAN REVIEW · ASSESSMENT V{research.version} (PROFILE V{research.profile_version})</span><h2>One profile. Connected pathways.</h2></div>
      <span className="tag">{research.is_active ? 'ACTIVE ASSESSMENT' : 'READ-ONLY HISTORY'}</span>
    </div>
    <div className="research-body">
      {!research.is_active && <p className="research-notice" role="status">Viewing preserved read-only assessment v{research.version}. Prior evidence, approvals and drafts cannot unlock newer revisions.</p>}
      {research.is_active && research.is_outdated && <p className="research-notice" role="status">Recommendations are outdated after a material fact update ({research.outdated_reason || 'profile changed'}). Request reassessment before approving.</p>}
      <p role="status">{active ? `Specialists are working: ${research.stage}.` : status === 'needs_review' ? 'Research needs attention. No options can be approved yet.' : status === 'completed' ? 'Approved route drafts are ready below.' : status.replaceAll('_', ' ')}</p>
      <p className="muted">Evidence supports requirements; it does not establish admission, employment or immigration eligibility.</p>
      {research.plan && <>
        <h3>Orchestrator’s recommendation</h3><p>{research.plan.combination_strategy}</p>
        <div className="route-plan">{research.plan.recommendations.map(route => <article key={route.track}><span className="tag">{route.priority}</span><h4>{trackName(route.track)}</h4><p>{route.rationale}</p><ul>{route.prerequisites_to_check.map((check, i) => <li key={i}>{check}</li>)}</ul></article>)}</div>
        {!!research.plan.missing_profile_information.length && <details><summary>Missing profile information</summary><ul>{research.plan.missing_profile_information.map((fact, i) => <li key={i}>{fact}</li>)}</ul><p>Add these facts to a new candidate assessment when available.</p></details>}
      </>}
      {!options.length && <p className="research-notice">{active ? 'Source-backed options will appear after research and verification.' : 'No source-backed options available. Review the limitations below; configure live research before refreshing a demonstration.'}</p>}
      <form onSubmit={submit} aria-labelledby={`${id}-review-title`}>
        <h3 id={`${id}-review-title`}>Review specialist options</h3>
        <fieldset disabled={busy || !unlocked}><legend>Select options to release for drafting</legend>
          {options.map(option => {
            const supported = eligible.includes(option.id);
            return <article className="research-option" key={option.id}>
              <span className="tag">{trackName(option.track)} · {supported ? 'SOURCE CHECKS PASSED' : 'BLOCKED'}</span>
              <h4>{option.title}</h4><p>{option.institution_or_authority}</p><p>{option.rationale}</p>
              <div className="research-check"><input id={`${id}-${option.id}`} name="options" type="checkbox" value={option.id} disabled={!supported} checked={unlocked ? chosen.includes(option.id) : research.approved_ids.includes(option.id)} onChange={event => { setError(''); setSelected(old => event.target.checked ? [...old, option.id] : old.filter(v => v !== option.id)); }} /><label htmlFor={`${id}-${option.id}`}>Select {option.title}</label></div>
              {!!research.verification?.issues[option.id]?.length && <ul className="research-notice">{research.verification.issues[option.id].map((issue, i) => <li key={i}>{issue}</li>)}</ul>}
              <details><summary>Requirements, candidate facts and evidence</summary>
                <ol>{option.requirements.map((requirement, index) => {
                  const review = research.verification?.reviews.find(r => r.option_id === option.id && r.requirement_index === index);
                  return <li key={index}><p><strong>{requirement.claim}</strong></p><p>Candidate assessment: {requirement.assessment.replaceAll('_', ' ')}. {requirement.candidate_fact ? `Supplied CV: “${requirement.candidate_fact}”` : 'Candidate fact is missing.'}</p><p>Verifier: {review ? `${review.verdict} — ${review.reason}` : 'Pending'}</p>
                    {requirement.evidence_ids.map(eid => { const evidence = research.evidence.find(e => e.id === eid); return evidence ? <div className="source-evidence" key={eid}><blockquote>{evidence.excerpt}</blockquote>{/^https:\/\//.test(evidence.url) && <a href={evidence.url} target="_blank" rel="noreferrer">{evidence.title} ↗</a>}<p>Retrieved {new Date(evidence.retrieved_at).toLocaleString()} · Evidence {eid}</p></div> : <p key={eid}>Evidence {eid} unavailable.</p>; })}
                  </li>;
                })}</ol>
              </details>
              <details><summary>Next steps and unresolved questions</summary><ol>{option.next_steps.map((step, i) => <li key={i}>{step}</li>)}</ol><ul>{option.unresolved_questions.map((question, i) => <li key={i}>{question}</li>)}</ul></details>
            </article>;
          })}
        </fieldset>
        {unlocked && <div className="review-form">
          <label htmlFor={`${id}-note`}>Review note (required)</label><p id={`${id}-note-hint`} className="muted">Record what you checked and what still needs confirmation. At least 10 characters.</p>
          <textarea id={`${id}-note`} name="review_note" aria-describedby={`${id}-note-hint`} required minLength={10} maxLength={3000} rows={3} value={note} disabled={busy} onChange={e => { setNote(e.target.value); setError(''); }} />
          <div className="research-check"><input id={`${id}-ack`} name="acknowledge_uncertainty" type="checkbox" required checked={acknowledged} disabled={busy} onChange={e => setAcknowledged(e.target.checked)} /><label htmlFor={`${id}-ack`}>I reviewed the sources, missing facts and completeness of requirements. Approval permits drafting only.</label></div>
          {error && <p ref={errorRef} tabIndex={-1} role="alert">{error}</p>}
          <div className="research-actions"><button className="secondary" type="button" disabled={busy} onClick={onReject}>Reject research</button><button type="submit" className="primary" disabled={busy || !eligible.length}>Approve selected & draft</button></div>
        </div>}
      </form>
      {!!research.proposal?.unavailable_tracks.length && <p>Unavailable tracks: {research.proposal.unavailable_tracks.map(trackName).join(', ')}.</p>}
      <ul>{[...new Set([...(research.proposal?.limitations ?? []), ...(research.verification?.limitations ?? []), ...research.questions])].map((limitation, i) => <li key={i}>{limitation}</li>)}</ul>
      {research.review_note && <p><strong>Human review:</strong> {research.review_note}</p>}
      <details><summary>Research activity and budget</summary><p>{research.budget.steps} / {research.budget.max_steps} model steps · {research.budget.tokens.toLocaleString()} / {research.budget.max_tokens.toLocaleString()} tokens · {research.budget.elapsed_seconds} / {research.budget.max_seconds} active seconds</p><ol>{research.tools.map((tool, i) => <li key={i}>{tool.stage}: {tool.name.replaceAll('_', ' ')} — {tool.status}</li>)}</ol></details>
      {research.is_active && ['failed', 'needs_review', 'rejected', 'awaiting_approval', 'completed'].includes(status) && <div className="research-refresh"><p className="muted">Versioned reassessment starts a new assessment with a fresh budget while preserving prior evidence, approvals and dossiers as read-only history.</p><button className="secondary" type="button" disabled={busy} onClick={onRestart}>Request versioned reassessment</button></div>}
    </div>
  </section>;
}

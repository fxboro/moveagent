'use client';
import { useMemo, useState } from 'react';
import { ArrowRight, CalendarDays, HelpCircle, Search } from 'lucide-react';
import type { CaseCounts, CaseQueue, CaseSummary, FactOrigin, InboxQuestion, VerificationState } from '../types';
import type { AnswerPayload } from './CaseRecord';

const queueLabels: Record<CaseQueue, string> = {
  my_decisions: 'My decisions',
  missing_information: 'Missing information',
  agents_working: 'Agents working',
  failed_jobs: 'Failed jobs',
  drafts_ready: 'Drafts ready',
};
const issueLabels: Record<string, string> = {
  missing_candidate_fact: 'Missing candidate fact',
  missing_source: 'Missing source',
  expired_evidence: 'Expired evidence',
  demo_limitation: 'Demo limitation',
  technical_failure: 'Technical failure',
};
const trackLabels: Record<string, string> = {
  masters: 'Master’s',
  bachelors: 'Bachelor’s',
  ausbildung: 'Ausbildung',
  skilled_work: 'Skilled work',
  opportunity_card: 'Opportunity Card',
  blue_card: 'EU Blue Card',
};
const actionLabels = {
  review_research: 'Review research',
  review_legacy: 'Review legacy batch',
  refresh_research: 'Review & refresh',
  retry: 'Review & retry',
  monitor: 'Open case',
  open_drafts: 'Open drafts',
};
const queueOrder: CaseQueue[] = [
  'my_decisions',
  'missing_information',
  'agents_working',
  'failed_jobs',
  'drafts_ready',
];

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? 'Date unavailable' : date.toLocaleString();
}

export default function CaseInboxView({
  cases,
  counts,
  selectedId,
  onOpen,
  onAnswerQuestion,
  busy = false,
  title = 'Case inbox',
  description = 'One primary queue per case. Open a row to inspect the authoritative action.',
  draftsOnly = false,
}: {
  cases: CaseSummary[];
  counts: CaseCounts;
  selectedId: number | null;
  onOpen: (item: CaseSummary) => void;
  onAnswerQuestion?: (candidateId: number, questionId: number, payload: AnswerPayload) => Promise<void>;
  busy?: boolean;
  title?: string;
  description?: string;
  draftsOnly?: boolean;
}) {
  const [queue, setQueue] = useState<CaseQueue | 'all'>(draftsOnly ? 'drafts_ready' : 'all');
  const [search, setSearch] = useState('');
  const [quickAnswer, setQuickAnswer] = useState<{ candidateId: number; question: InboxQuestion } | null>(null);
  const [answerText, setAnswerText] = useState('');
  const [answerOrigin, setAnswerOrigin] = useState<FactOrigin>('question_answer');
  const [answerState, setAnswerState] = useState<VerificationState>('self_reported');
  const [answerQuote, setAnswerQuote] = useState('');
  const [answerError, setAnswerError] = useState('');
  const filtered = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return cases.filter(item => {
      if (draftsOnly && item.queue !== 'drafts_ready') return false;
      if (queue !== 'all' && item.queue !== queue) return false;
      if (!query) return true;
      return [
        item.name,
        item.status,
        item.workflow,
        item.responsible_role ?? 'unassigned',
        item.blocker,
        item.next_action,
        ...item.recommended_tracks,
        ...item.issues.map(issue => `${issue.code} ${issue.detail}`),
      ].join(' ').toLocaleLowerCase().includes(query);
    });
  }, [cases, draftsOnly, queue, search]);

  return <section className="panel case-inbox" aria-labelledby="case-inbox-title">
    <div className="section-head">
      <div><span className="eyebrow">ACTIONABLE CASES · READ-ONLY SUMMARY</span><h2 id="case-inbox-title">{title}</h2></div>
      <span className="tag">{cases.length} CASES</span>
    </div>
    <p className="inbox-description">{description}</p>
    {!draftsOnly && <div className="queue-filters" aria-label="Filter case queue">
      <button className={queue === 'all' ? 'active' : ''} aria-pressed={queue === 'all'} onClick={() => setQueue('all')}>All cases <strong>{cases.length}</strong></button>
      {queueOrder.map(key => <button key={key} className={queue === key ? 'active' : ''} aria-pressed={queue === key} onClick={() => setQueue(key)}>{queueLabels[key]} <strong>{counts[key]}</strong></button>)}
    </div>}
    <div className="case-search">
      <Search aria-hidden="true" size={16} />
      <label className="sr-only" htmlFor="case-search">Search all case summaries</label>
      <input id="case-search" type="search" value={search} placeholder={draftsOnly ? 'Search ready drafts' : 'Search candidate, track, owner, blocker or action'} onChange={event => setSearch(event.target.value)} />
      {(search || (queue !== 'all' && !draftsOnly)) && <button type="button" onClick={() => { setSearch(''); setQueue(draftsOnly ? 'drafts_ready' : 'all'); }}>Clear filters</button>}
    </div>
    {!filtered.length ? <div className="case-empty">
      <h3>{cases.length ? 'No cases match this view.' : 'Your inbox is clear.'}</h3>
      <p>{cases.length ? 'Try a different queue or a shorter search. Your case and review input remain selected.' : 'Add a candidate to begin assessment. No workflow runs are started while this page loads.'}</p>
    </div> : <div className="case-table-region" role="region" aria-labelledby="case-table-caption" tabIndex={0}>
      <table>
        <caption id="case-table-caption">{title}. Queue: {queue === 'all' ? 'all cases' : queueLabels[queue]}. {filtered.length} matching cases.</caption>
        <thead><tr><th scope="col">Candidate</th><th scope="col">Tracks & role</th><th scope="col">Exact blocker</th><th scope="col">Last activity</th><th scope="col">Next action</th><th scope="col">Due</th></tr></thead>
        <tbody>{filtered.map(item => <tr key={item.id} className={selectedId === item.id ? 'selected' : ''}>
          <th scope="row" data-label="Candidate">
            <button className="case-name" type="button" onClick={() => onOpen(item)} aria-current={selectedId === item.id ? 'true' : undefined}>
              <span>{item.name}</span>
              <small>
                {item.workflow === 'legacy' ? 'LEGACY · 10 choices' : `RESEARCH${item.assessment_version ? ` v${item.assessment_version}` : ''}`}
                {' · '}profile v{item.profile_version ?? 1} · {item.status.replaceAll('_', ' ')}
              </small>
            </button>
            <div className="inbox-badges">
              <span className={`queue-badge ${item.queue}`}>{queueLabels[item.queue]}</span>
              {item.is_outdated && <span className="queue-badge missing_information">Outdated</span>}
            </div>
          </th>
          <td data-label="Tracks & role">
            <strong className="track-list">{item.recommended_tracks.length ? item.recommended_tracks.map(track => trackLabels[track] ?? track).join(' · ') : 'Tracks not yet recommended'}</strong>
            <small>Owner: {item.responsible_role ?? 'Unassigned'}</small>
          </td>
          <td data-label="Exact blocker">
            <p>{item.blocker}</p>
            {!!item.issues.length && <details><summary>{item.issues.length} classified {item.issues.length === 1 ? 'issue' : 'issues'}</summary><ul>{item.issues.map((issue, index) => <li key={`${issue.code}-${index}`}><strong>{issueLabels[issue.code]}:</strong> {issue.detail}</li>)}</ul></details>}
            {onAnswerQuestion && !!item.open_questions?.length && (
              <div className="inbox-questions">
                <button
                  type="button"
                  className="text-button"
                  disabled={busy}
                  onClick={() => {
                    setQuickAnswer({ candidateId: item.id, question: item.open_questions[0] });
                    setAnswerText('');
                    setAnswerOrigin('question_answer');
                    setAnswerState('self_reported');
                    setAnswerQuote('');
                    setAnswerError('');
                  }}
                >
                  <HelpCircle size={13} /> Answer open question ({item.open_questions.length})
                </button>
                {quickAnswer && quickAnswer.candidateId === item.id && (
                  <form
                    className="inbox-answer-form"
                    onSubmit={async event => {
                      event.preventDefault();
                      const trimmed = answerText.trim();
                      const trimmedQuote = answerQuote.trim();
                      if (!trimmed) {
                        setAnswerError('Enter an answer before saving.');
                        return;
                      }
                      if (answerState === 'verified_document' && (answerOrigin !== 'verified_document' || trimmedQuote.length < 3)) {
                        setAnswerError('Verified documents require document origin and an exact quote.');
                        return;
                      }
                      setAnswerError('');
                      await onAnswerQuestion(item.id, quickAnswer.question.id, {
                        answer_text: trimmed,
                        mark_unknown: false,
                        category: quickAnswer.question.category,
                        label: quickAnswer.question.question.slice(0, 120),
                        origin: answerOrigin,
                        verification_state: answerState,
                        source_quote: trimmedQuote || null,
                      });
                      setQuickAnswer(null);
                    }}
                  >
                    <p className="muted"><strong>Question:</strong> {quickAnswer.question.question}</p>
                    <label>
                      Answer
                      <input type="text" required value={answerText} onChange={e => { setAnswerText(e.target.value); setAnswerError(''); }} placeholder="Provide verified or self-reported fact" />
                    </label>
                    <label>
                      Origin
                      <select value={answerOrigin} onChange={e => { const next = e.target.value as FactOrigin; setAnswerOrigin(next); setAnswerState(next === 'verified_document' ? 'verified_document' : 'self_reported'); }}>
                        <option value="question_answer">Question answer (self-reported)</option>
                        <option value="candidate_statement">Candidate statement (self-reported)</option>
                        <option value="verified_document">Verified document</option>
                      </select>
                    </label>
                    {answerOrigin === 'verified_document' && (
                      <label>
                        Exact document quote
                        <input type="text" required value={answerQuote} onChange={e => { setAnswerQuote(e.target.value); setAnswerError(''); }} placeholder="Exact excerpt from document" />
                      </label>
                    )}
                    {answerError && <p role="alert" className="memory-error">{answerError}</p>}
                    <div className="inbox-answer-actions">
                      <button type="button" className="text-button" onClick={() => setQuickAnswer(null)}>Cancel</button>
                      <button type="submit" className="secondary" disabled={busy}>Save answer</button>
                    </div>
                  </form>
                )}
              </div>
            )}
          </td>
          <td data-label="Last activity"><time dateTime={item.last_activity}>{formatDate(item.last_activity)}</time></td>
          <td data-label="Next action">
            <p>{item.next_action}</p>
            <button className="case-action secondary" type="button" onClick={() => onOpen(item)}>{actionLabels[item.action]} <ArrowRight size={14} /></button>
          </td>
          <td data-label="Due">{item.due_at ? <time className="due-date" dateTime={item.due_at}><CalendarDays size={14} />{formatDate(item.due_at)}</time> : <span className="muted">No due date</span>}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    {!draftsOnly && <p className="queue-precedence">Primary queue precedence: failed jobs → missing information → my decisions → agents working → drafts ready. Secondary issues remain visible but never double-count a case.</p>}
  </section>;
}

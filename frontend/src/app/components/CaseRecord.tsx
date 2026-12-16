'use client';
import { useId, useRef, useState } from 'react';
import { CheckCircle2, Clock, FileCheck2, HelpCircle, History, Plus, RefreshCw } from 'lucide-react';
import type {
  CandidateFact,
  CaseQuestion,
  CaseRecord,
  FactCategory,
  FactOrigin,
  VerificationState,
} from '../types';

const categoryLabels: Record<FactCategory, string> = {
  education: 'Education',
  subject_credits: 'Subject credits',
  experience: 'Experience',
  languages: 'Languages',
  career_goals: 'Career goals',
  location_preferences: 'Location preferences',
  funding: 'Funding',
  offer_details: 'Offer details',
};

const originLabels: Record<FactOrigin, string> = {
  cv_intake: 'CV intake',
  candidate_statement: 'Candidate statement',
  consultant_note: 'Consultant note',
  verified_document: 'Verified document',
  question_answer: 'Question answer',
};

const verificationLabels: Record<VerificationState, string> = {
  verified_document: 'Verified document',
  self_reported: 'Self-reported',
  unknown: 'Unknown',
};

const categories = Object.keys(categoryLabels) as FactCategory[];

export type FactPayload = {
  category: FactCategory;
  label: string;
  value: string | null;
  origin: FactOrigin;
  recorded_date?: string;
  verification_state: VerificationState;
  source_quote: string | null;
};

export type AnswerPayload = {
  answer_text: string | null;
  mark_unknown: boolean;
  category: FactCategory;
  label: string;
  origin: FactOrigin;
  recorded_date?: string;
  verification_state: VerificationState;
  source_quote: string | null;
};

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

export default function CaseRecordPanel({
  record,
  isOutdated,
  outdatedReason,
  canReassess,
  busy,
  onAddFact,
  onCorrectFact,
  onAnswerQuestion,
  onReassess,
}: {
  record: CaseRecord;
  isOutdated: boolean;
  outdatedReason: string | null;
  canReassess: boolean;
  busy: boolean;
  onAddFact: (payload: FactPayload) => Promise<void>;
  onCorrectFact: (factId: number, payload: FactPayload) => Promise<void>;
  onAnswerQuestion: (questionId: number, payload: AnswerPayload) => Promise<void>;
  onReassess: (reason: string) => Promise<void>;
}) {
  const uid = useId();
  const [section, setSection] = useState<'facts' | 'questions' | 'timeline'>('facts');
  const [categoryFilter, setCategoryFilter] = useState<FactCategory | 'all'>('all');
  const [editingFact, setEditingFact] = useState<CandidateFact | null>(null);
  const [showFactForm, setShowFactForm] = useState(false);

  const [category, setCategory] = useState<FactCategory>('languages');
  const [label, setLabel] = useState('');
  const [value, setValue] = useState('');
  const [markUnknown, setMarkUnknown] = useState(false);
  const [origin, setOrigin] = useState<FactOrigin>('consultant_note');
  const [verificationState, setVerificationState] = useState<VerificationState>('self_reported');
  const [sourceQuote, setSourceQuote] = useState('');
  const [recordedDate, setRecordedDate] = useState('');
  const [formError, setFormError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');
  const errorRef = useRef<HTMLParagraphElement>(null);

  const [answering, setAnswering] = useState<CaseQuestion | null>(null);
  const [answerText, setAnswerText] = useState('');
  const [answerUnknown, setAnswerUnknown] = useState(false);
  const [answerOrigin, setAnswerOrigin] = useState<FactOrigin>('question_answer');
  const [answerState, setAnswerState] = useState<VerificationState>('self_reported');
  const [answerQuote, setAnswerQuote] = useState('');
  const [answerError, setAnswerError] = useState('');
  const answerErrorRef = useRef<HTMLParagraphElement>(null);

  const currentFacts = record.facts.filter(f => f.is_current);
  const supersededFacts = record.facts.filter(f => !f.is_current);
  const visibleFacts = categoryFilter === 'all'
    ? currentFacts
    : currentFacts.filter(f => f.category === categoryFilter);
  const openQuestions = record.questions.filter(q => q.status === 'open');
  const resolvedQuestions = record.questions.filter(q => q.status !== 'open');

  function startNewFact() {
    setEditingFact(null);
    setCategory('languages');
    setLabel('');
    setValue('');
    setMarkUnknown(false);
    setOrigin('consultant_note');
    setVerificationState('self_reported');
    setSourceQuote('');
    setRecordedDate('');
    setFormError('');
    setShowFactForm(true);
  }

  function startCorrectFact(fact: CandidateFact) {
    setEditingFact(fact);
    setCategory(fact.category);
    setLabel(fact.label);
    setValue(fact.value ?? '');
    setMarkUnknown(fact.verification_state === 'unknown');
    setOrigin(fact.origin);
    setVerificationState(fact.verification_state);
    setSourceQuote(fact.source_quote ?? '');
    setRecordedDate('');
    setFormError('');
    setShowFactForm(true);
  }

  function handleOriginChange(nextOrigin: FactOrigin) {
    setOrigin(nextOrigin);
    if (markUnknown) return;
    if (nextOrigin === 'verified_document') {
      setVerificationState('verified_document');
    } else if (verificationState === 'verified_document') {
      setVerificationState('self_reported');
    }
  }

  async function submitFact(event: React.FormEvent) {
    event.preventDefault();
    const trimmedLabel = label.trim();
    const trimmedValue = value.trim();
    const trimmedQuote = sourceQuote.trim();
    if (trimmedLabel.length < 2) {
      setFormError('Enter a descriptive fact label (at least 2 characters).');
      requestAnimationFrame(() => errorRef.current?.focus());
      return;
    }
    if (!markUnknown && !trimmedValue) {
      setFormError('Enter a fact value or check "Mark value as unknown".');
      requestAnimationFrame(() => errorRef.current?.focus());
      return;
    }
    const effectiveState: VerificationState = markUnknown ? 'unknown' : verificationState;
    if (effectiveState === 'verified_document' && (origin !== 'verified_document' || trimmedQuote.length < 3)) {
      setFormError('Verified documents require origin "Verified document" and an exact source quote or citation.');
      requestAnimationFrame(() => errorRef.current?.focus());
      return;
    }
    setFormError('');
    const payload: FactPayload = {
      category,
      label: trimmedLabel,
      value: markUnknown ? null : trimmedValue,
      origin,
      recorded_date: recordedDate.trim() || undefined,
      verification_state: effectiveState,
      source_quote: trimmedQuote || null,
    };
    if (editingFact) {
      await onCorrectFact(editingFact.id, payload);
      setStatusMessage(`Corrected "${trimmedLabel}" (superseding v${editingFact.version}).`);
    } else {
      await onAddFact(payload);
      setStatusMessage(`Recorded "${trimmedLabel}" in candidate memory.`);
    }
    setShowFactForm(false);
    setEditingFact(null);
  }

  function openAnswer(question: CaseQuestion) {
    setAnswering(question);
    setAnswerText('');
    setAnswerUnknown(false);
    setAnswerOrigin('question_answer');
    setAnswerState('self_reported');
    setAnswerQuote('');
    setAnswerError('');
  }

  async function submitAnswer(event: React.FormEvent) {
    event.preventDefault();
    if (!answering) return;
    const trimmed = answerText.trim();
    const trimmedQuote = answerQuote.trim();
    if (!answerUnknown && !trimmed) {
      setAnswerError('Enter an answer or check "Mark as unknown".');
      requestAnimationFrame(() => answerErrorRef.current?.focus());
      return;
    }
    const effectiveState: VerificationState = answerUnknown ? 'unknown' : answerState;
    if (effectiveState === 'verified_document' && (answerOrigin !== 'verified_document' || trimmedQuote.length < 3)) {
      setAnswerError('Verified document answers require origin "Verified document" and an exact source quote.');
      requestAnimationFrame(() => answerErrorRef.current?.focus());
      return;
    }
    setAnswerError('');
    await onAnswerQuestion(answering.id, {
      answer_text: answerUnknown ? null : trimmed,
      mark_unknown: answerUnknown,
      category: answering.category,
      label: answering.question.slice(0, 120),
      origin: answerOrigin,
      verification_state: effectiveState,
      source_quote: trimmedQuote || null,
    });
    setStatusMessage(`Answered question and updated profile memory.`);
    setAnswering(null);
  }

  return (
    <section className="panel case-record" aria-labelledby={`${uid}-title`}>
      <div className="section-head">
        <div>
          <span className="eyebrow">CASE MEMORY · PROFILE V{record.profile_version}</span>
          <h2 id={`${uid}-title`}>Persistent case record</h2>
        </div>
        <div className="record-actions">
          <button type="button" className="secondary" disabled={busy} onClick={startNewFact}>
            <Plus size={14} /> Add fact
          </button>
          {canReassess && (
            <button
              type="button"
              className={isOutdated ? 'primary' : 'secondary'}
              disabled={busy}
              onClick={() => onReassess(isOutdated ? 'Reassessment after material fact update' : 'Consultant requested reassessment')}
            >
              <RefreshCw size={14} /> {isOutdated ? 'Reassess updated profile' : 'Request reassessment'}
            </button>
          )}
        </div>
      </div>

      {isOutdated && (
        <div className="outdated-banner" role="status">
          <strong>Recommendations outdated:</strong>{' '}
          {outdatedReason || 'Candidate facts changed after the active assessment ran. Request reassessment before approving.'}
        </div>
      )}

      {statusMessage && <p className="record-status" role="status" aria-live="polite">{statusMessage}</p>}

      <div className="record-tabs" role="tablist" aria-label="Case record sections">
        <button type="button" role="tab" aria-selected={section === 'facts'} className={section === 'facts' ? 'active' : ''} onClick={() => setSection('facts')}>
          <FileCheck2 size={14} /> Structured facts <strong>{currentFacts.length}</strong>
        </button>
        <button type="button" role="tab" aria-selected={section === 'questions'} className={section === 'questions' ? 'active' : ''} onClick={() => setSection('questions')}>
          <HelpCircle size={14} /> Outstanding questions <strong>{openQuestions.length}</strong>
        </button>
        <button type="button" role="tab" aria-selected={section === 'timeline'} className={section === 'timeline' ? 'active' : ''} onClick={() => setSection('timeline')}>
          <History size={14} /> Case timeline <strong>{record.timeline.length}</strong>
        </button>
      </div>

      {showFactForm && (
        <form className="memory-form" onSubmit={submitFact} aria-labelledby={`${uid}-fact-form-title`} noValidate>
          <h3 id={`${uid}-fact-form-title`}>
            {editingFact ? `Correct fact: ${editingFact.label} (supersedes v${editingFact.version})` : 'Record candidate fact'}
          </h3>
          <p className="muted">Original CV text stays intact. Self-reported statements are never silently promoted to verified documents.</p>
          <div className="memory-form-grid">
            <label htmlFor={`${uid}-cat`}>
              Category
              <select id={`${uid}-cat`} name="category" value={category} onChange={e => setCategory(e.target.value as FactCategory)}>
                {categories.map(cat => <option key={cat} value={cat}>{categoryLabels[cat]}</option>)}
              </select>
            </label>
            <label htmlFor={`${uid}-label`}>
              Fact label *
              <input id={`${uid}-label`} name="label" required minLength={2} maxLength={160} aria-invalid={!!formError && label.trim().length < 2} value={label} placeholder="e.g., German B2 certificate" onChange={e => { setLabel(e.target.value); setFormError(''); }} />
            </label>
            <label htmlFor={`${uid}-origin`}>
              Origin
              <select id={`${uid}-origin`} name="origin" value={origin} onChange={e => handleOriginChange(e.target.value as FactOrigin)}>
                {(Object.keys(originLabels) as FactOrigin[]).map(key => <option key={key} value={key}>{originLabels[key]}</option>)}
              </select>
            </label>
            <label htmlFor={`${uid}-vstate`}>
              Verification state
              <select id={`${uid}-vstate`} name="verification_state" disabled={markUnknown} value={markUnknown ? 'unknown' : verificationState} onChange={e => setVerificationState(e.target.value as VerificationState)}>
                <option value="self_reported">Self-reported statement</option>
                <option value="verified_document" disabled={origin !== 'verified_document'}>Verified document (requires document origin & quote)</option>
                <option value="unknown">Unknown</option>
              </select>
            </label>
            <label htmlFor={`${uid}-date`}>
              Fact date (optional)
              <input id={`${uid}-date`} name="recorded_date" type="date" value={recordedDate} onChange={e => setRecordedDate(e.target.value)} />
            </label>
          </div>
          <div className="research-check">
            <input id={`${uid}-unknown`} name="mark_unknown" type="checkbox" checked={markUnknown} onChange={e => { setMarkUnknown(e.target.checked); if (e.target.checked) setVerificationState('unknown'); else setVerificationState(origin === 'verified_document' ? 'verified_document' : 'self_reported'); setFormError(''); }} />
            <label htmlFor={`${uid}-unknown`}>Mark value as unknown</label>
          </div>
          {!markUnknown && (
            <label htmlFor={`${uid}-value`}>
              Recorded value *
              <input id={`${uid}-value`} name="value" required maxLength={2000} aria-invalid={!!formError && !value.trim()} value={value} placeholder="e.g., Goethe-Zertifikat B2 (86/100)" onChange={e => { setValue(e.target.value); setFormError(''); }} />
            </label>
          )}
          <label htmlFor={`${uid}-quote`}>
            Exact source quote {verificationState === 'verified_document' && !markUnknown ? '(required for verified document)' : '(optional)'}
            <textarea id={`${uid}-quote`} name="source_quote" rows={2} maxLength={2000} value={sourceQuote} placeholder="Exact verbatim excerpt from the certificate, transcript or CV" onChange={e => { setSourceQuote(e.target.value); setFormError(''); }} />
          </label>
          {formError && <p ref={errorRef} tabIndex={-1} role="alert" className="memory-error">{formError}</p>}
          <div className="research-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => { setShowFactForm(false); setEditingFact(null); }}>Cancel</button>
            <button type="submit" className="primary" disabled={busy}>{editingFact ? 'Save superseding version' : 'Save fact'}</button>
          </div>
        </form>
      )}

      {section === 'facts' && (
        <div className="record-body">
          <div className="fact-filter-bar" aria-label="Filter facts by category">
            <button type="button" className={categoryFilter === 'all' ? 'active' : ''} aria-pressed={categoryFilter === 'all'} onClick={() => setCategoryFilter('all')}>All ({currentFacts.length})</button>
            {categories.map(cat => {
              const count = currentFacts.filter(f => f.category === cat).length;
              return <button key={cat} type="button" className={categoryFilter === cat ? 'active' : ''} aria-pressed={categoryFilter === cat} onClick={() => setCategoryFilter(cat)}>{categoryLabels[cat]} ({count})</button>;
            })}
          </div>
          {!visibleFacts.length ? (
            <p className="muted">No current facts recorded in this category yet. Use &ldquo;Add fact&rdquo; to record verified documents, self-reported statements, or explicit unknowns.</p>
          ) : (
            <ul className="fact-list">
              {visibleFacts.map(fact => (
                <li key={fact.id} className="fact-card">
                  <div className="fact-card-top">
                    <span className="tag">{categoryLabels[fact.category]}</span>
                    <span className={`verify-badge ${fact.verification_state}`}>{verificationLabels[fact.verification_state]}</span>
                    <span className="muted">v{fact.version} · profile v{fact.profile_version}</span>
                    <button type="button" className="text-button" disabled={busy} onClick={() => startCorrectFact(fact)}>Correct fact</button>
                  </div>
                  <h4>{fact.label}</h4>
                  <p className="fact-value">{fact.value ?? 'Unknown / not yet provided'}</p>
                  {fact.source_quote && <blockquote className="fact-quote">&ldquo;{fact.source_quote}&rdquo;</blockquote>}
                  <small className="muted">Origin: {originLabels[fact.origin]} · Date: {formatDate(fact.recorded_date)}</small>
                </li>
              ))}
            </ul>
          )}
          {!!supersededFacts.length && (
            <details className="superseded-history">
              <summary>Superseded fact versions ({supersededFacts.length})</summary>
              <ul>
                {supersededFacts.map(fact => (
                  <li key={fact.id}>
                    <strong>{fact.label} (v{fact.version}, {verificationLabels[fact.verification_state]}):</strong>{' '}
                    {fact.value ?? 'Unknown'} — superseded by fact #{fact.superseded_by_id} ({formatDate(fact.recorded_date)})
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {section === 'questions' && (
        <div className="record-body">
          {!openQuestions.length ? (
            <p className="muted">No open missing-information questions for this candidate.</p>
          ) : (
            <ul className="question-list">
              {openQuestions.map(q => (
                <li key={q.id} className="question-card">
                  <div>
                    <span className="tag">{categoryLabels[q.category]}</span>
                    <p>{q.question}</p>
                  </div>
                  <button type="button" className="secondary" disabled={busy} onClick={() => openAnswer(q)}>Answer question</button>
                </li>
              ))}
            </ul>
          )}
          {answering && (
            <form className="memory-form" onSubmit={submitAnswer} aria-labelledby={`${uid}-ans-title`} noValidate>
              <h3 id={`${uid}-ans-title`}>Answer: {answering.question}</h3>
              <div className="memory-form-grid">
                <label htmlFor={`${uid}-aorigin`}>
                  Origin
                  <select id={`${uid}-aorigin`} name="origin" value={answerOrigin} onChange={e => { const next = e.target.value as FactOrigin; setAnswerOrigin(next); if (!answerUnknown) setAnswerState(next === 'verified_document' ? 'verified_document' : 'self_reported'); }}>
                    {(Object.keys(originLabels) as FactOrigin[]).map(key => <option key={key} value={key}>{originLabels[key]}</option>)}
                  </select>
                </label>
                <label htmlFor={`${uid}-astate`}>
                  Verification state
                  <select id={`${uid}-astate`} name="verification_state" disabled={answerUnknown} value={answerUnknown ? 'unknown' : answerState} onChange={e => setAnswerState(e.target.value as VerificationState)}>
                    <option value="self_reported">Self-reported statement</option>
                    <option value="verified_document" disabled={answerOrigin !== 'verified_document'}>Verified document</option>
                    <option value="unknown">Unknown</option>
                  </select>
                </label>
              </div>
              <div className="research-check">
                <input id={`${uid}-aunk`} type="checkbox" checked={answerUnknown} onChange={e => { setAnswerUnknown(e.target.checked); if (e.target.checked) setAnswerState('unknown'); else setAnswerState(answerOrigin === 'verified_document' ? 'verified_document' : 'self_reported'); setAnswerError(''); }} />
                <label htmlFor={`${uid}-aunk`}>Mark as unknown for now</label>
              </div>
              {!answerUnknown && (
                <label htmlFor={`${uid}-atext`}>
                  Answer / recorded fact value *
                  <input id={`${uid}-atext`} name="answer_text" required value={answerText} onChange={e => { setAnswerText(e.target.value); setAnswerError(''); }} />
                </label>
              )}
              <label htmlFor={`${uid}-aquote`}>
                Exact source quote {answerState === 'verified_document' && !answerUnknown ? '(required)' : '(optional)'}
                <textarea id={`${uid}-aquote`} name="source_quote" rows={2} value={answerQuote} onChange={e => { setAnswerQuote(e.target.value); setAnswerError(''); }} />
              </label>
              {answerError && <p ref={answerErrorRef} tabIndex={-1} role="alert" className="memory-error">{answerError}</p>}
              <div className="research-actions">
                <button type="button" className="secondary" disabled={busy} onClick={() => setAnswering(null)}>Cancel</button>
                <button type="submit" className="primary" disabled={busy}>Save answer &amp; update memory</button>
              </div>
            </form>
          )}
          {!!resolvedQuestions.length && (
            <details className="superseded-history">
              <summary>Answered questions ({resolvedQuestions.length})</summary>
              <ul>
                {resolvedQuestions.map(q => (
                  <li key={q.id}>
                    <CheckCircle2 size={13} /> <strong>{q.question}:</strong> {q.answer_text} ({q.answered_at ? formatDate(q.answered_at) : ''})
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {section === 'timeline' && (
        <div className="record-body">
          {!record.timeline.length ? (
            <p className="muted">No case timeline events recorded yet.</p>
          ) : (
            <ol className="case-timeline">
              {record.timeline.map(entry => (
                <li key={entry.id}>
                  <span className="timeline-dot" />
                  <div className="timeline-meta">
                    <strong>{entry.actor}</strong>
                    <span className="tag">{entry.event_type.replaceAll('_', ' ')}</span>
                    <span className="muted">profile v{entry.profile_version}</span>
                  </div>
                  <p>{entry.summary}</p>
                  <small className="muted"><Clock size={11} /> {formatDate(entry.created_at)}</small>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}

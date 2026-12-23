'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  Bell,
  ChevronDown,
  CircleHelp,
  FileText,
  Globe2,
  LayoutDashboard,
  Loader2,
  Plus,
  Radio,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Upload,
  Users,
  X,
} from 'lucide-react';
import AssessmentComparisonPanel from './components/AssessmentComparison';
import CaseInboxView from './components/CaseInbox';
import Departments from './components/Departments';
import ModelSettings from './components/ModelSettings';
import IntakeBriefPanel from './components/IntakeBrief';
import CaseRecordPanel, { type AnswerPayload, type FactPayload } from './components/CaseRecord';
import OpportunityMatrix from './components/OpportunityMatrix';
import UniversityApproval from './components/UniversityApproval';
import ResearchReview from './components/ResearchReview';
import { api, type CaseInbox, type CaseSummary, type Detail, type PrivacyHealth } from './types';

type Tab = 'overview' | 'candidates' | 'dossiers' | 'review' | 'departments' | 'models';

export default function CommandCenter() {
  const [inbox, setInbox] = useState<CaseInbox | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [selectedAssessmentId, setSelectedAssessmentId] = useState<number | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showIntake, setShowIntake] = useState(false);
  const [privacyHealth, setPrivacyHealth] = useState<PrivacyHealth | null>(null);
  const intakeModalRef = useRef<HTMLElement | null>(null);
  const intakeTriggerRef = useRef<HTMLButtonElement | null>(null);
  const [name, setName] = useState('');
  const [cv, setCv] = useState('');
  const [language, setLanguage] = useState('None');
  const [checking, setChecking] = useState('');
  const [tab, setTab] = useState<Tab>('overview');
  const selectedRef = useRef(selectedId);
  const selectedAssessmentRef = useRef(selectedAssessmentId);
  const pendingScroll = useRef(false);
  selectedRef.current = selectedId;
  selectedAssessmentRef.current = selectedAssessmentId;

  const refresh = useCallback(async () => {
    const data = await api<CaseInbox>('/case-inbox');
    setInbox(data);
    const id = selectedRef.current;
    const aid = selectedAssessmentRef.current;
    if (id !== null) {
      const query = aid !== null ? `?assessment_id=${aid}` : '';
      const current = await api<Detail>(`/candidates/${id}${query}`);
      if (selectedRef.current === id && selectedAssessmentRef.current === aid) setDetail(current);
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    const load = () => refresh().catch(e => {
      if (mounted) setError(e instanceof Error ? e.message : 'Connection failed');
    });
    void load();
    const timer = window.setInterval(load, 3000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, [refresh]);

  useEffect(() => {
    let mounted = true;
    const loadPrivacy = () => api<PrivacyHealth>('/health').then(data => {
      if (mounted) setPrivacyHealth(data);
    }).catch(() => {
      if (mounted) setPrivacyHealth(null);
    });
    void loadPrivacy();
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    if (!showIntake) return;
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const modal = intakeModalRef.current;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) {
        event.preventDefault();
        setShowIntake(false);
        return;
      }
      if (event.key !== 'Tab' || !modal) return;
      const controls = Array.from(modal.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), a[href]',
      ));
      if (controls.length === 0) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      if (previouslyFocused && document.contains(previouslyFocused)) previouslyFocused.focus();
      else intakeTriggerRef.current?.focus();
    };
  }, [showIntake, busy]);

  useEffect(() => {
    setDetail(null);
    if (selectedId !== null) {
      void refresh().catch(e => setError(e instanceof Error ? e.message : 'Candidate failed to load'));
    }
  }, [selectedId, selectedAssessmentId, refresh]);

  const activeDetail = detail?.id === selectedId ? detail : null;
  useEffect(() => {
    if (activeDetail && pendingScroll.current) {
      pendingScroll.current = false;
      requestAnimationFrame(() => {
        document.getElementById(
          tab === 'dossiers' ? 'case-drafts' : 'case-review',
        )?.scrollIntoView({ block: 'start' });
      });
    }
  }, [activeDetail, tab]);

  async function action(fn: (candidateId: number) => Promise<unknown>) {
    if (!activeDetail) {
      setError('The selected case changed. Open the case again before continuing.');
      return;
    }
    const candidateId = activeDetail.id;
    setBusy(true);
    setError('');
    try {
      await fn(candidateId);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Operation failed');
    } finally {
      setBusy(false);
    }
  }

  async function ingest(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const result = await api<{ candidate_id: number }>('/candidates/triage', {
        method: 'POST',
        body: JSON.stringify({ name, raw_cv_text: cv, language_level: language }),
      });
      setSelectedId(result.candidate_id);
      setTab('review');
      setShowIntake(false);
      setName('');
      setCv('');
      pendingScroll.current = true;
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Candidate intake failed');
    } finally {
      setBusy(false);
    }
  }

  async function check(source: string) {
    setChecking(source);
    setError('');
    try {
      await api('/checks', {
        method: 'POST',
        body: JSON.stringify({ source, institution_name: 'General portal check' }),
      });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Check failed');
    } finally {
      setChecking('');
    }
  }

  async function exportFile(format: string) {
    await action(async candidateId => {
      const aid = activeDetail?.research?.assessment_id;
      const query = aid ? `?assessment_id=${aid}` : '';
      const response = await fetch(`/api/candidates/${candidateId}/export/${format}${query}`);
      if (!response.ok) throw new Error('Export failed. The dossier must be completed first.');
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `candidate-${candidateId}-dossier.${format}`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  async function answerInboxQuestion(candidateId: number, questionId: number, payload: AnswerPayload) {
    setBusy(true);
    setError('');
    try {
      await api(`/candidates/${candidateId}/questions/${questionId}/answer`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save answer');
    } finally {
      setBusy(false);
    }
  }

  function openCase(item: CaseSummary) {
    pendingScroll.current = true;
    setSelectedAssessmentId(null);
    setSelectedId(item.id);
    setTab(item.action === 'open_drafts' ? 'dossiers' : 'review');
  }

  const cases = inbox?.cases ?? [];
  const counts = inbox?.counts ?? {
    my_decisions: 0,
    missing_information: 0,
    agents_working: 0,
    failed_jobs: 0,
    drafts_ready: 0,
  };
  const working = counts.agents_working;
  const navigation = [
    { id: 'overview' as const, label: 'Command center', icon: LayoutDashboard },
    { id: 'departments' as const, label: 'Departments', icon: Radio },
    { id: 'models' as const, label: 'Model settings', icon: SlidersHorizontal },
    { id: 'candidates' as const, label: 'Candidate portfolio', icon: Users },
    { id: 'dossiers' as const, label: 'Document studio', icon: FileText },
  ];
  const pageTitle = tab === 'departments' ? 'Departments' : tab === 'models' ? 'Model settings' : tab === 'dossiers'
    ? 'Document studio'
    : tab === 'candidates'
      ? 'Candidate portfolio'
      : tab === 'review'
        ? 'Case review'
        : 'The command center';

  useEffect(() => { document.title = `MoveAgent | ${pageTitle}`; }, [pageTitle]);

  return <div className="app-shell">
    <aside className="sidebar">
      <a href="/" className="brand" aria-label="MoveAgent home"><Wordmark /></a>
      <div className="workspace-tag"><span className="green-dot" /> PRIVATE WORKSPACE</div>
      <p className="nav-label">OPERATIONS</p>
      <nav>{navigation.map(({ id, label, icon: Icon }) => <button key={id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}><Icon size={18} />{label}{id === 'candidates' && <span className="nav-count">{cases.length}</span>}</button>)}</nav>
      <p className="nav-label intelligence">INTELLIGENCE</p>
      <a className="nav-link" href="#market"><Globe2 size={18} /> Market pulse</a>
      <a className="nav-link" href="#activity"><Radio size={18} /> Agent activity{working > 0 && <span className="green-dot" />}</a>
      <div className="sidebar-bottom">
        <div className="concierge-card"><ShieldCheck size={22} /><p>Human judgment.<br /><span>Machine precision.</span></p><small>Every application begins<br />with your approval.</small></div>
        <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer" className="nav-link"><CircleHelp size={17} /> API documentation</a>
        <div className="operator"><span>MA</span><div>Principal advocate<small>Single-user workspace</small></div></div>
      </div>
    </aside>

    <div className="main-shell">
      <header className="topbar">
        <div><span className="muted">Workspace</span><span className="slash">/</span>{pageTitle}</div>
        <div className="topbar-right"><span className="status-dot" />{inbox ? `${inbox.mode === 'demo' ? 'Demo' : 'Live'} mode` : 'Connecting'}
          {privacyHealth?.privacy_policy && <span className="privacy-status" title={`${privacyHealth.privacy_policy}${privacyHealth.local_inference ? ` · ${privacyHealth.local_inference.status}` : ''}`}>
            {privacyHealth.privacy_policy.replaceAll('_', '-')}
          </span>}
          <a href="#market" aria-label="View market updates"><Bell size={18} /></a><span className="avatar">MA</span></div>
      </header>
      <main>
        <div className="page-heading">
          <div><span className="eyebrow gold">PRECISION PLACEMENT. EXCEPTIONAL FUTURES.</span><h1>{pageTitle}<span className="gold">.</span></h1><p>{tab === 'departments' ? 'Accountable roles, persisted handoffs and director control.' : tab === 'models' ? 'Tested routes, spending ceilings and policy rollback.' : tab === 'overview' ? 'Start with the next decision, not a candidate dropdown.' : tab === 'review' ? 'Review the selected case, evidence and approval state.' : 'Search persisted cases without exposing profile bodies.'}</p></div>
          <button ref={intakeTriggerRef} className="primary" onClick={() => setShowIntake(true)}><Plus size={17} /> New candidate</button>
        </div>
        {error && <div className="error" role="alert">{error}<button onClick={() => { setError(''); void refresh().catch(e => setError(e.message)); }} aria-label="Retry connection">Retry</button></div>}
        {inbox?.mode === 'demo' && <div className="demo-banner"><Sparkles size={15} /> Demonstration workspace — demo cases cannot authorize live research or drafting. Live GPT-4o requires backend configuration.</div>}
        {privacyHealth?.privacy_policy === 'local_only' && <div className="demo-banner" role="status">
          <ShieldCheck size={15} /> Local-only extraction — model calls and external tools are blocked. {privacyHealth.local_inference?.setup || 'Local inference status unavailable.'}
        </div>}
        {privacyHealth?.privacy_policy === 'hybrid' && <div className="demo-banner" role="status">
          <ShieldCheck size={15} /> Hybrid policy — candidate text and local transcripts stay local; cloud stages receive only authorized fields. External tools are disabled.
        </div>}

        {tab === 'departments' && <Departments onOpenCase={id => {
          setSelectedId(id);
          setSelectedAssessmentId(null);
          setTab('review');
          pendingScroll.current = true;
        }} />}

        {tab === 'models' && <ModelSettings />}

        {tab === 'overview' && <>
          <div className="stats">
            <Stat label="MY DECISIONS" value={counts.my_decisions} caption="Human gates ready for review" icon={<ShieldCheck size={18} />} />
            <Stat label="MISSING INFORMATION" value={counts.missing_information} caption="Facts or source support needed" icon={<Users size={18} />} />
            <Stat label="AGENTS / FAILURES" value={counts.agents_working + counts.failed_jobs} caption={`${counts.agents_working} working · ${counts.failed_jobs} failed`} icon={<Radio size={18} />} />
            <Stat label="DRAFTS READY" value={counts.drafts_ready} caption="Editable and awaiting final review" icon={<FileText size={18} />} />
          </div>
          <CaseInboxView cases={cases} counts={counts} selectedId={selectedId} onOpen={openCase} onAnswerQuestion={answerInboxQuestion} busy={busy} />
        </>}

        {tab === 'candidates' && <CaseInboxView
          cases={cases}
          counts={counts}
          selectedId={selectedId}
          onOpen={openCase}
          onAnswerQuestion={answerInboxQuestion}
          busy={busy}
          title="All candidate cases"
          description="Search the complete persisted portfolio. Both research and separate legacy workflows retain their own approval controls."
        />}

        {tab === 'dossiers' && <CaseInboxView
          cases={cases}
          counts={counts}
          selectedId={selectedId}
          onOpen={openCase}
          title="Ready drafts"
          description="Only completed cases appear here. Opening a case keeps draft review and export within that candidate."
          draftsOnly
        />}

        {tab === 'review' && <button className="back-button" type="button" onClick={() => setTab('overview')}><ArrowLeft size={15} /> Back to case inbox</button>}
        {(tab === 'review' || tab === 'dossiers') && activeDetail && <>
          <div className="workspace-grid">
            <div className="workspace-main">
              <div className="candidate-bar">
                <div className="candidate-avatar">{activeDetail.name.slice(0, 2).toUpperCase()}</div>
                <div><span className="eyebrow">SELECTED CASE · PROFILE V{activeDetail.profile_version ?? 1}</span><strong className="candidate-name">{activeDetail.name}</strong></div>
                <span className="candidate-state">{activeDetail.current_status.replaceAll('_', ' ')}</span>
                {((activeDetail.current_status === 'failed' && !activeDetail.research?.is_outdated) || (activeDetail.current_status === 'rejected' && !activeDetail.research)) && <button className="secondary" disabled={busy} onClick={() => action(candidateId => api(`/candidates/${candidateId}/retry`, { method: 'POST' }))}>Retry selected case</button>}
              </div>
              {activeDetail.error && <p className="error" role="alert">{activeDetail.error}</p>}
              {tab === 'review' && <div id="case-review">
                {activeDetail.case_record && (
                  <IntakeBriefPanel key={`${activeDetail.id}:${activeDetail.research?.assessment_id}:intake`}
                    data={activeDetail.intelligence} isActive={Boolean(activeDetail.research?.is_active)}
                    onRefresh={refresh} />
                )}
                {activeDetail.case_record && (
                  <CaseRecordPanel
                    key={`${activeDetail.id}:record`}
                    record={activeDetail.case_record}
                    isOutdated={Boolean(activeDetail.research?.is_outdated)}
                    outdatedReason={activeDetail.research?.outdated_reason ?? null}
                    canReassess={Boolean(activeDetail.research) && ['failed', 'needs_review', 'rejected', 'awaiting_approval', 'completed'].includes(activeDetail.current_status)}
                    busy={busy}
                    onAddFact={async (payload: FactPayload) => {
                      await action(candidateId => api(`/candidates/${candidateId}/facts`, {
                        method: 'POST',
                        body: JSON.stringify(payload),
                      }));
                    }}
                    onCorrectFact={async (factId: number, payload: FactPayload) => {
                      await action(candidateId => api(`/candidates/${candidateId}/facts/${factId}/correct`, {
                        method: 'POST',
                        body: JSON.stringify(payload),
                      }));
                    }}
                    onAnswerQuestion={async (questionId: number, payload: AnswerPayload) => {
                      await action(candidateId => api(`/candidates/${candidateId}/questions/${questionId}/answer`, {
                        method: 'POST',
                        body: JSON.stringify(payload),
                      }));
                    }}
                    onReassess={async (reason: string) => {
                      await action(async candidateId => {
                        await api(`/candidates/${candidateId}/assessments/reassess`, {
                          method: 'POST',
                          body: JSON.stringify({
                            reason,
                            expected_profile_version: activeDetail.profile_version ?? 1,
                          }),
                        });
                        setSelectedAssessmentId(null);
                      });
                    }}
                  />
                )}
                {!!activeDetail.assessments?.length && (
                  <AssessmentComparisonPanel
                    assessments={activeDetail.assessments}
                    viewedAssessmentId={activeDetail.research?.assessment_id ?? null}
                    comparison={activeDetail.assessment_comparison}
                    onSelectAssessment={assessmentId => setSelectedAssessmentId(assessmentId)}
                  />
                )}
                <OpportunityMatrix scores={activeDetail.triage_matrix} demo={activeDetail.mode === 'demo' || inbox?.mode === 'demo'} />
                {activeDetail.research
                  ? <ResearchReview
                    key={`${activeDetail.id}:${activeDetail.research.assessment_id}:${activeDetail.research.status}:${activeDetail.research.is_outdated}`}
                    research={activeDetail.research}
                    status={activeDetail.research.status}
                    busy={busy}
                    onApprove={(ids, note) => action(candidateId => api(`/candidates/${candidateId}/research/approve`, {
                      method: 'POST',
                      body: JSON.stringify({
                        option_ids: ids,
                        acknowledge_uncertainty: true,
                        review_note: note,
                        assessment_id: activeDetail.research?.assessment_id,
                        profile_version: activeDetail.profile_version ?? 1,
                      }),
                    }))}
                    onReject={() => action(candidateId => api(`/candidates/${candidateId}/reject`, { method: 'POST' }))}
                    onRestart={() => action(async candidateId => {
                      await api(`/candidates/${candidateId}/assessments/reassess`, {
                        method: 'POST',
                        body: JSON.stringify({
                          reason: 'Consultant requested versioned reassessment from review panel',
                          expected_profile_version: activeDetail.profile_version ?? 1,
                        }),
                      });
                      setSelectedAssessmentId(null);
                    })}
                  />
                  : <UniversityApproval
                    key={`${activeDetail.id}:${activeDetail.matches.map(match => match.id).join(',')}`}
                    matches={activeDetail.matches}
                    status={activeDetail.current_status}
                    busy={busy}
                    onApprove={ids => action(candidateId => api(`/candidates/${candidateId}/approve`, {
                      method: 'POST',
                      body: JSON.stringify({ approved_ids: ids }),
                    }))}
                    onReject={() => action(candidateId => api(`/candidates/${candidateId}/reject`, { method: 'POST' }))}
                  />}
              </div>}
              <section className="panel" id={tab === 'dossiers' ? 'case-drafts' : 'dossiers'}>
                <div className="section-head"><div><span className="eyebrow">03 / APPLICATION CRAFT</span><h2>Strategic dossier</h2></div><FileText size={20} className="gold" /></div>
                {activeDetail.dossiers.length ? <div className="dossier-list">{activeDetail.dossiers.map(dossier => <details key={dossier.id}><summary>{dossier.document_type.replaceAll('_', ' ')}<ChevronDown size={15} /></summary><pre>{dossier.content}</pre></details>)}</div> : <p className="section-intro">{tab === 'dossiers' ? 'This case does not have completed drafts yet. Choose a drafts-ready case above.' : 'Route-specific drafts unlock after your research approval.'}</p>}
                <div className="document-footer"><span className="muted">Confidential · Editable · Human review required</span><button className="secondary" disabled={(activeDetail.research ? activeDetail.research.status !== 'completed' : activeDetail.current_status !== 'completed') || busy} onClick={() => exportFile('docx')}><ArrowDownToLine size={14} /> Word</button><button className="primary" disabled={(activeDetail.research ? activeDetail.research.status !== 'completed' : activeDetail.current_status !== 'completed') || busy} onClick={() => exportFile('pdf')}><ArrowDownToLine size={14} /> PDF dossier</button></div>
              </section>
            </div>
            <aside className="right-column">
              <section className="panel market" id="market">
                <div className="section-head"><h2>Market pulse</h2><Radio size={17} className="gold" /></div>
                <p className="eyebrow">OFFICIAL SOURCES · ON DEMAND</p>
                <div className="pulse-intro"><span className="pulse-orbit"><Globe2 size={30} /></span><h3>Intelligence you can verify.</h3><p>Check official portals before making a placement decision.</p></div>
                {[{ id: 'anabin', title: 'Anabin / KMK', text: 'Institution recognition' }, { id: 'zab', title: 'ZAB', text: 'Qualification evaluation' }, { id: 'migration', title: 'Make it in Germany', text: 'Migration requirements' }].map(source => <div className="source-row" key={source.id}><div><h4>{source.title}</h4><p>{source.text}</p></div><button aria-label={`Check ${source.title}`} disabled={!!checking} onClick={() => check(source.id)}>{checking === source.id ? <Loader2 size={16} className="spin" /> : <ArrowRight size={17} />}</button></div>)}
                <div className="pulse-results">{inbox?.checks.slice(0, 3).map(checkResult => <div key={checkResult.id}><span className="tag">{checkResult.status.replaceAll('_', ' ')}</span><a href={checkResult.source_url} target="_blank" rel="noreferrer">{checkResult.source} ↗</a><p>{checkResult.note}</p><small>{new Date(checkResult.checked_at).toLocaleString()}</small></div>)}</div>
                <p className="footnote">Portal availability does not verify an institution or migration eligibility. No unverified regulatory alerts are displayed.</p>
              </section>
              <button className="intake-card" onClick={() => setShowIntake(true)}><span className="upload-circle"><Upload size={23} /></span><h3>A new beginning.</h3><p>Ingest candidate credentials<br />and uncover the next pathway.</p><span className="gold">Add candidate profile <ArrowRight size={14} /></span></button>
              <section className="panel activity" id="activity">
                <div className="section-head"><h2>Agent activity</h2><span className="green-dot" /></div>
                {activeDetail.events.length ? <ol>{activeDetail.events.slice(-7).reverse().map(event => <li key={event.id}><span className="timeline-dot" /><h4>{event.agent}</h4><p>{event.message}</p><small>{new Date(event.created_at).toLocaleTimeString()}</small></li>)}</ol> : <div className="activity-empty"><Radio size={21} /><p>Agents are on standby.</p><small>Your workflow history appears here.</small></div>}
              </section>
            </aside>
          </div>
        </>}
        {(tab === 'review' || tab === 'dossiers') && !activeDetail && <div className="panel case-empty"><h3>{selectedId === null ? 'Choose a case from the inbox.' : 'Loading the selected case…'}</h3><p>Open a case summary to load only that candidate’s full review payload.</p></div>}
        <footer className="page-footer"><Wordmark /><span>Private by design. Guided by you.</span></footer>
      </main>
    </div>

    {showIntake && <div className="modal-backdrop" onClick={event => {
      if (event.target === event.currentTarget && !busy) setShowIntake(false);
    }}>
      <section ref={intakeModalRef} className="modal" role="dialog" aria-modal="true" aria-labelledby="intake-title">
        <button className="close" aria-label="Close intake" disabled={busy} onClick={() => setShowIntake(false)}><X size={20} /></button>
        <span className="eyebrow gold">CANDIDATE INTAKE</span><h2 id="intake-title">The next chapter starts here.</h2>
        <p>Paste extracted CV or transcript text. Profiles remain in your local database; live mode sends them to OpenAI for assessment.</p>
        {privacyHealth?.privacy_policy === 'local_only' && <p role="status" className="gold">Local-only policy active. MoveAgent will not send this text to OpenAI or external tools.</p>}
        {privacyHealth?.privacy_policy === 'hybrid' && <p role="status" className="gold">Hybrid policy active. Local extraction receives the text; cloud stages receive only authorized redacted fields.</p>}
        <form onSubmit={ingest}>
          <label>Candidate name<input autoFocus required maxLength={120} value={name} onChange={event => setName(event.target.value)} /></label>
          <label>German language level<select value={language} onChange={event => setLanguage(event.target.value)}>{['None', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2'].map(level => <option key={level}>{level}</option>)}</select></label>
          <label>CV / transcript text<textarea required minLength={30} maxLength={30000} rows={8} placeholder="Qualifications, work experience, subject credits, languages and placement goals…" value={cv} onChange={event => setCv(event.target.value)} /></label>
          <label className="file-label">Or load a plain text file<input type="file" accept=".txt,text/plain" onChange={async event => {
            const file = event.target.files?.[0];
            if (!file) return;
            if (file.size > 120000) {
              setError('Text file is too large. Use up to 30,000 characters.');
              return;
            }
            setCv((await file.text()).slice(0, 30000));
          }} /></label>
          {error && <p role="alert" className="gold">{error}</p>}
          <button className="primary" disabled={busy || !name.trim() || cv.trim().length < 30}>{busy ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />} Begin pathway research</button>
        </form>
      </section>
    </div>}
  </div>;
}

function Wordmark() {
  return <span className="brand-wordmark">Move<span>Agent</span></span>;
}

function Stat({ label, value, caption, icon }: {
  label: string;
  value: number;
  caption: string;
  icon: React.ReactNode;
}) {
  return <div className="stat"><div><span className="eyebrow">{label}</span>{icon}</div><strong>{String(value).padStart(2, '0')}</strong><p>{caption}</p></div>;
}

'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../types';

type Department = {
  id: string; name: string; mission: string; inputs: string[]; allowed_tools: string[];
  output_contract: string; human_decision_boundary: string; success_measure: string;
  enabled: boolean; implementation: string; accountable_to: string;
  active_count: number; blocked_count: number; oldest_pending_at: string | null; last_outcome: string | null;
};
type Dispatch = { paused: boolean; worker_active: boolean; max_workers: number; max_claims_per_wake: number };
type Assignment = {
  id: number; owner: string; scope: string; candidate_id: number | null; assessment_id: number | null;
  profile_version: number | null; mode: string; objective: string; priority: number; due_at: string | null;
  fact_ids: number[]; evidence_ids: number[]; dependency_ids: number[];
  budget: { max_steps: number; max_tokens: number; max_seconds: number };
  state: string; attempts: number; max_attempts: number; blocker: string | null; next_action: string;
  result: Record<string, unknown> | null; can_retry: boolean; can_resume: boolean;
};
type Handoff = { id: number; assignment_id: number; actor: string; event_type: string; summary: string; created_at: string };
type DepartmentDetail = { department: Department; assignments: Assignment[]; events: Handoff[] };
type Registry = { departments: Department[]; dispatch: Dispatch };

function label(value: string) { return value.replaceAll('_', ' '); }
function date(value: string | null) { return value ? new Date(value).toLocaleString() : 'Not known'; }

export default function Departments({ onOpenCase }: { onOpenCase: (id: number) => void }) {
  const [registry, setRegistry] = useState<Registry | null>(null);
  const [selected, setSelected] = useState('university_placement');
  const [detail, setDetail] = useState<DepartmentDetail | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const acting = useRef(false);
  const selection = useRef(selected);
  selection.current = selected;

  const refresh = useCallback(async () => {
    const id = selection.current;
    const [data, queue] = await Promise.all([
      api<Registry>('/departments'), api<DepartmentDetail>(`/departments/${id}`),
    ]);
    setRegistry(data);
    if (selection.current === id) setDetail(queue);
  }, []);

  useEffect(() => {
    let active = true;
    let loading = false;
    const load = async () => {
      if (loading) return;
      loading = true;
      try { await refresh(); }
      catch (e) { if (active) setError(e instanceof Error ? e.message : 'Departments failed to load'); }
      finally { loading = false; }
    };
    void load();
    const timer = window.setInterval(() => { void load(); }, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [refresh, selected]);

  async function act(path: string, action: string) {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(path, { method: 'POST', body: JSON.stringify({ action }) });
      await refresh();
      setNotice(action === 'pause' ? 'Dispatch paused. Running work may finish; completed work is retained.' : 'Request recorded. The queue retains its checkpoints and shared run limits.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Department action failed');
    } finally { acting.current = false; setBusy(false); }
  }

  const current = detail?.department.id === selected ? detail : null;
  return <section className="departments panel" aria-labelledby="departments-heading">
    <div className="section-head"><h2 id="departments-heading">Departments</h2><span className="tag">CHIEF OF STAFF COORDINATION</span></div>
    <div className="department-body">
      <p>The managing director owns every decision. Only implemented handlers receive assignments. No department needs a separate server or model subscription.</p>
      {error && <div className="error" role="alert">{error}<button onClick={() => { setError(''); void refresh().catch(e => setError(e instanceof Error ? e.message : 'Reload failed')); }}>Reload departments</button></div>}
      <p role="status">{notice}</p>
      {!registry ? <p>Loading department registry...</p> : <>
        <div className="department-controls">
          <p>Dispatch: <strong>{registry.dispatch.paused ? 'Paused' : 'Enabled'}</strong> · {registry.dispatch.worker_active ? 'Worker active' : 'Worker idle'} · One local worker</p>
          <button className="secondary" disabled={busy} onClick={() => act('/dispatch/control', registry.dispatch.paused ? 'resume' : 'pause')}>
            {registry.dispatch.paused ? 'Resume dispatch' : 'Pause dispatch'}
          </button>
          {!registry.dispatch.paused && <button className="secondary" disabled={busy || registry.dispatch.worker_active} onClick={() => act('/dispatch/control', 'resume')}>Check pending work</button>}
        </div>
        <ul className="department-grid">
          {registry.departments.map(role => <li key={role.id}>
            <h3><button type="button" aria-pressed={selected === role.id} onClick={() => { setSelected(role.id); setDetail(null); }}>{role.name}</button></h3>
            <p>{role.enabled ? 'Operational' : 'Planned - not dispatchable'}</p>
            <dl>
              <dt>Owner</dt><dd>{role.name}</dd>
              <dt>Active / blocked</dt><dd>{role.active_count} / {role.blocked_count}</dd>
              <dt>Oldest pending</dt><dd>{date(role.oldest_pending_at)}</dd>
              <dt>Last outcome</dt><dd>{role.last_outcome ? label(role.last_outcome) : 'No assignments yet'}</dd>
            </dl>
          </li>)}
        </ul>
      </>}
      {!current ? <p>Loading selected department...</p> : <section aria-labelledby="department-detail-heading">
        <h3 id="department-detail-heading">{current.department.name}: permissions and queue</h3>
        <p>{current.department.mission}</p>
        <dl className="department-permissions">
          <dt>Accountable to</dt><dd>{current.department.accountable_to}</dd>
          <dt>Inputs</dt><dd>{current.department.inputs.join('; ')}</dd>
          <dt>Allowed tools</dt><dd>{current.department.allowed_tools.join(', ') || 'None - planned role'}</dd>
          <dt>Output contract</dt><dd>{current.department.output_contract}</dd>
          <dt>Human boundary</dt><dd>{current.department.human_decision_boundary}</dd>
          <dt>Success measure</dt><dd>{current.department.success_measure}</dd>
        </dl>
        {current.assignments.length === 0 && <p>No assignments. Planned departments cannot receive work.</p>}
        <ul className="assignment-list">
          {current.assignments.map(task => <li key={task.id}>
            <article>
              <h4>Assignment #{task.id}: {label(task.state)}</h4>
              <p>{task.objective}</p>
              <p>Owner: {task.owner} · {task.mode} · {task.scope} scope · Assessment #{task.assessment_id ?? 'none'} · Profile v{task.profile_version ?? 'none'}</p>
              <p>Priority: {task.priority} · Due: {date(task.due_at)} · Attempts: {task.attempts}/{task.max_attempts}</p>
              {task.blocker && <p className="research-notice">Stopped because: {task.blocker}</p>}
              <p>Next action: {task.next_action}</p>
              <div className="department-controls">
                {task.candidate_id !== null && <button className="secondary" onClick={() => { if (task.candidate_id !== null) onOpenCase(task.candidate_id); }}>Open case #{task.candidate_id}</button>}
                {task.can_retry && <button className="secondary" disabled={busy} onClick={() => act(`/assignments/${task.id}/actions`, 'retry')}>Retry assignment #{task.id}</button>}
                {task.can_resume && <button className="secondary" disabled={busy} onClick={() => act(`/assignments/${task.id}/actions`, 'resume')}>Resume assignment #{task.id}</button>}
                {!['completed', 'cancelled'].includes(task.state) && <button className="secondary" disabled={busy} onClick={() => act(`/assignments/${task.id}/actions`, 'cancel')}>Cancel assignment #{task.id}</button>}
              </div>
              <details><summary>References, shared budget and result for #{task.id}</summary>
                <p>Permitted facts: {task.fact_ids.join(', ') || 'None'} · Evidence: {task.evidence_ids.join(', ') || 'None'} · Dependencies: {task.dependency_ids.join(', ') || 'None'}</p>
                <p>Shared assessment ceiling: {task.budget.max_steps} steps, {task.budget.max_tokens} tokens, {task.budget.max_seconds} seconds. Retries never reset consumption.</p>
                <pre>{JSON.stringify(task.result, null, 2)}</pre>
              </details>
              <details><summary>Handoff history for #{task.id}</summary>
                <ol>{current.events.filter(event => event.assignment_id === task.id).map(event => <li key={event.id}>
                  <strong>{event.actor}</strong> · {label(event.event_type)} · {date(event.created_at)}<p>{event.summary}</p>
                </li>)}</ol>
              </details>
            </article>
          </li>)}
        </ul>
      </section>}
    </div>
  </section>;
}

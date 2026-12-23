'use client';
import { useEffect, useState } from 'react';
import { api } from '../types';

type Policy = {
  id: number; key: string; version: string; operation: string; department: string | null;
  provider: string; model: string; protocol: string; capabilities: string[];
  data_permissions: Record<string, boolean>; estimated_price: Record<string, number>;
  preference: number; enabled: boolean; active: boolean; reason: string;
};
type Settings = {
  providers: { provider: string; status: string; model: string; protocol: string; setup: string }[];
  policies: Policy[]; history: { id: number; policy_id: number; version: string; snapshot: Record<string, unknown>; action: string; created_at: string }[];
  ceiling: { daily_usd: number | null; monthly_usd: number | null; hard: boolean };
  budget_remaining: { daily_micro_usd: number | null; monthly_micro_usd: number | null };
  usage: { attempt_key: string; provider: string; model: string; operation: string; status: string; error_code: string | null; input_tokens: number; cached_input_tokens: number; output_tokens: number; total_tokens: number; latency_ms: number; created_at: string }[];
  spending: { attempt_key: string; operation: string; provider: string; model: string; estimated_micro_usd: number; actual_micro_usd: number; status: string; unresolved_reason: string | null; resolved_at: string | null }[];
  excluded_costs: string[];
  local_usage: { status: string; model: string; note: string };
};

export default function ModelSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const [model, setModel] = useState('');
  const [reason, setReason] = useState('');
  const [daily, setDaily] = useState('');
  const [monthly, setMonthly] = useState('');
  const [hard, setHard] = useState(false);
  const [dryRun, setDryRun] = useState<Record<string, unknown> | null>(null);
  const [dryOperation, setDryOperation] = useState('standard_planning');
  const [dryDepartment, setDryDepartment] = useState('');

  async function refresh() {
    const data = await api<Settings>('/model-settings');
    setSettings(data);
  }

  useEffect(() => {
    refresh().catch(e => setError(e instanceof Error ? e.message : 'Model settings failed to load'));
  }, []);

  function choose(policy: Policy) {
    setSelected(policy.id);
    setModel(policy.model);
    setReason('');
  }

  async function edit(enabled: boolean) {
    if (selected === null || reason.trim().length < 3) {
      setError('A reason of at least three characters is required.');
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api<Settings>(`/model-settings/policies/${selected}/edit`, {
        method: 'POST',
        body: JSON.stringify({ enabled, reason: reason.trim(), model: model.trim() || null }),
      });
      await refresh();
      setNotice(`Policy ${enabled ? 'enabled' : 'disabled'} and recorded in version history.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Policy update failed');
    } finally {
      setBusy(false);
    }
  }

  async function saveCeiling(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api('/model-settings/spending', {
        method: 'POST',
        body: JSON.stringify({
          daily_usd: daily === '' ? null : Number(daily),
          monthly_usd: monthly === '' ? null : Number(monthly),
          hard,
        }),
      });
      await refresh();
      setNotice('Spending ceiling updated.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Spending update failed');
    } finally {
      setBusy(false);
    }
  }

  async function preview() {
    setBusy(true);
    setError('');
    try {
      const result = await api<Record<string, unknown>>('/model-settings/dry-run', {
        method: 'POST',
        body: JSON.stringify({ operation: dryOperation, department: dryDepartment || null }),
      });
      setDryRun(result);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Dry-run failed');
    } finally {
      setBusy(false);
    }
  }

  async function rollback(historyId: number) {
    if (selected === null) {
      setError('Choose a policy before rolling it back.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await api<Settings>(`/model-settings/policies/${selected}/rollback`, {
        method: 'POST',
        body: JSON.stringify({ history_id: historyId }),
      });
      await refresh();
      setNotice('Policy configuration rolled back and recorded as a new version.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Rollback failed');
    } finally {
      setBusy(false);
    }
  }

  return <section className="model-settings panel" aria-labelledby="model-settings-heading">
    <div className="section-head">
      <h2 id="model-settings-heading">Model settings</h2>
      <span className="tag">DIRECTOR CONFIGURATION</span>
    </div>
    {error && <div className="error" role="alert">{error}</div>}
    <p role="status">{notice}</p>
    {!settings ? <p>Loading model readiness...</p> : <>
      <div className="model-settings-grid">
        <section aria-labelledby="provider-heading">
          <h3 id="provider-heading">Provider readiness</h3>
          <ul className="provider-list">
            {settings.providers.map(provider => <li key={provider.provider}>
              <strong>{provider.provider}</strong>
              <span className={`tag ${provider.status === 'ready' || provider.status === 'available' ? 'tag-good' : ''}`}>
                {provider.status}
              </span>
              <p>{provider.model} · {provider.protocol}</p>
              {provider.setup && <p>{provider.setup}</p>}
            </li>)}
          </ul>
        </section>
        <section aria-labelledby="spending-heading">
          <h3 id="spending-heading">Spending ceiling</h3>
          <form onSubmit={saveCeiling} aria-labelledby="spending-heading">
            <div className="field-row">
              <label htmlFor="daily-ceiling">Daily USD</label>
              <input id="daily-ceiling" name="daily_usd" type="number" min="0" step="0.000001" value={daily} onChange={e => setDaily(e.target.value)} />
              <label htmlFor="monthly-ceiling">Monthly USD</label>
              <input id="monthly-ceiling" name="monthly_usd" type="number" min="0" step="0.000001" value={monthly} onChange={e => setMonthly(e.target.value)} />
            </div>
            <label><input type="checkbox" name="hard" checked={hard} onChange={e => setHard(e.target.checked)} /> Hard ceiling</label>
            <button className="secondary" type="submit" disabled={busy}>Save ceiling</button>
          </form>
          <p>Daily remaining: {settings.budget_remaining.daily_micro_usd === null ? 'Unlimited' : `${(settings.budget_remaining.daily_micro_usd / 1_000_000).toFixed(6)} USD`}</p>
          <p>Monthly remaining: {settings.budget_remaining.monthly_micro_usd === null ? 'Unlimited' : `${(settings.budget_remaining.monthly_micro_usd / 1_000_000).toFixed(6)} USD`}</p>
          <p>Hard: {settings.ceiling.hard ? 'Enabled' : 'Disabled'} · No spending authorization is assumed.</p>
        </section>
      </div>

      <section aria-labelledby="routing-heading">
        <h3 id="routing-heading">Task mappings and routing policies</h3>
        <div className="routing-policy-grid">
          {settings.policies.map(policy => <article key={policy.id} className={selected === policy.id ? 'policy-card selected' : 'policy-card'}>
            <h4>{policy.operation}</h4>
            <p>{policy.department ?? 'All departments'} · {policy.provider} · {policy.model}</p>
            <p>Version {policy.version} · preference {policy.preference}</p>
            <p>{policy.enabled ? 'Enabled' : 'Disabled'} · {policy.active ? 'Active' : 'Inactive'}</p>
            <p>{policy.reason}</p>
            <button type="button" className="secondary" onClick={() => choose(policy)}>Edit policy</button>
          </article>)}
        </div>
      </section>

      {selected !== null && <form className="policy-edit" onSubmit={event => { event.preventDefault(); void edit(true); }} aria-label="Edit selected routing policy">
        <h3>Edit policy</h3>
        <label htmlFor="policy-model">Model ID</label>
        <input id="policy-model" name="model" value={model} onChange={e => setModel(e.target.value)} />
        <label htmlFor="policy-reason">Change reason</label>
        <textarea id="policy-reason" name="reason" value={reason} onChange={e => setReason(e.target.value)} required minLength={3} />
        <div className="department-controls">
          <button type="submit" className="primary" disabled={busy}>Enable / update route</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => void edit(false)}>Disable route</button>
        </div>
      </form>}

      <section aria-labelledby="dry-run-heading">
        <h3 id="dry-run-heading">Synthetic dry-run preview</h3>
        <form onSubmit={event => { event.preventDefault(); void preview(); }}>
          <label htmlFor="dry-operation">Operation</label>
          <select id="dry-operation" value={dryOperation} onChange={e => setDryOperation(e.target.value)}>
            <option>local_extraction</option>
            <option>economical_routine</option>
            <option>standard_research</option>
            <option>standard_planning</option>
            <option>complex_review</option>
            <option>visual_analysis</option>
          </select>
          <label htmlFor="dry-department">Department</label>
          <input id="dry-department" value={dryDepartment} onChange={e => setDryDepartment(e.target.value)} />
          <button type="submit" className="secondary" disabled={busy}>Preview synthetic route</button>
        </form>
        {dryRun && <pre>{JSON.stringify(dryRun, null, 2)}</pre>}
      </section>

      <section aria-labelledby="usage-heading">
        <h3 id="usage-heading">Usage, latency and unresolved charges</h3>
        {settings.usage.length === 0 ? <p>No model usage recorded.</p> : <div className="table-wrapper" role="region" aria-label="Model usage" tabIndex={0}>
          <table><thead><tr><th>Provider/model</th><th>Operation</th><th>Status</th><th>Input</th><th>Cached</th><th>Output</th><th>Latency</th></tr></thead>
            <tbody>{settings.usage.map(row => <tr key={row.attempt_key}><td>{row.provider} / {row.model}</td><td>{row.operation}</td><td>{row.status}</td><td>{row.input_tokens}</td><td>{row.cached_input_tokens}</td><td>{row.output_tokens}</td><td>{row.latency_ms} ms</td></tr>)}</tbody>
          </table>
        </div>}
        <p>Local usage: {settings.local_usage.status} · {settings.local_usage.model}. {settings.local_usage.note}</p>
        <p>Costs excluded: {settings.excluded_costs.join('; ')}</p>
      </section>

      <section aria-labelledby="history-heading">
        <h3 id="history-heading">Version history</h3>
        {settings.history.length === 0 ? <p>No policy edits recorded.</p> : <ul className="history-list">{settings.history.map(item => <li key={item.id}>
          <p>Policy #{item.policy_id} · {item.version} · {item.action} · {item.created_at}</p>
          {selected !== null && <button type="button" className="secondary" disabled={busy} onClick={() => void rollback(item.id)}>Rollback to this snapshot</button>}
        </li>)}</ul>}
      </section>
    </>}
  </section>;
}

'use client';
import { GitCompareArrows, History } from 'lucide-react';
import type { AssessmentComparison, AssessmentSummary } from '../types';

const trackLabels: Record<string, string> = {
  masters: 'Master’s',
  bachelors: 'Bachelor’s',
  ausbildung: 'Ausbildung',
  skilled_work: 'Skilled work',
  opportunity_card: 'Opportunity Card',
  blue_card: 'EU Blue Card',
};

const trackName = (value: string) => trackLabels[value] ?? value;

export default function AssessmentComparisonPanel({
  assessments,
  viewedAssessmentId,
  comparison,
  onSelectAssessment,
}: {
  assessments: AssessmentSummary[];
  viewedAssessmentId: number | null;
  comparison: AssessmentComparison | null;
  onSelectAssessment: (assessmentId: number) => void;
}) {
  if (!assessments.length) return null;

  return (
    <section className="panel assessment-history" aria-label="Assessment versions and comparison">
      <div className="section-head">
        <div>
          <span className="eyebrow">VERSIONED ASSESSMENTS · READ-ONLY HISTORY</span>
          <h2>Assessment versions ({assessments.length})</h2>
        </div>
        <History size={18} className="gold" />
      </div>

      <div className="assessment-pills" role="group" aria-label="Choose assessment version">
        {assessments.map(item => {
          const selected = viewedAssessmentId === item.id;
          return (
            <button
              key={item.id}
              type="button"
              className={selected ? 'active' : ''}
              aria-pressed={selected}
              onClick={() => onSelectAssessment(item.id)}
            >
              <span>v{item.version} · {item.is_active ? 'Active' : 'Read-only'}</span>
              <small>profile v{item.profile_version} · {item.status.replaceAll('_', ' ')}{item.is_outdated ? ' · outdated' : ''}</small>
            </button>
          );
        })}
      </div>

      {comparison && (
        <div className="comparison-box">
          <div className="comparison-head">
            <GitCompareArrows size={16} className="gold" />
            <h3>
              Before / after: Assessment v{comparison.from_assessment.version} (profile v{comparison.from_assessment.profile_version})
              {' → '}Assessment v{comparison.to_assessment.version} (profile v{comparison.to_assessment.profile_version})
            </h3>
          </div>

          <div className="comparison-grid">
            <div>
              <h4>Facts changed ({comparison.facts_changed.length})</h4>
              {!comparison.facts_changed.length ? (
                <p className="muted">No structured fact changes between these profile versions.</p>
              ) : (
                <ul>
                  {comparison.facts_changed.map(change => (
                    <li key={change.fact_id}>
                      <strong>{change.label}</strong> ({change.category.replaceAll('_', ' ')}):{' '}
                      {change.previous_value ? `${change.previous_value} (${change.previous_verification_state?.replaceAll('_', ' ')})` : 'None'}
                      {' → '}
                      {change.new_value ?? 'Unknown'} ({change.new_verification_state.replaceAll('_', ' ')})
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div>
              <h4>Route &amp; option delta</h4>
              <ul>
                <li>Eligible options: {comparison.eligible_before.length} → {comparison.eligible_after.length}</li>
                {!!comparison.tracks_added.length && <li>Tracks added: {comparison.tracks_added.map(trackName).join(', ')}</li>}
                {!!comparison.tracks_removed.length && <li>Tracks removed: {comparison.tracks_removed.map(trackName).join(', ')}</li>}
                {!!comparison.options_added.length && <li>Options added: {comparison.options_added.map(o => o.title).join(', ')}</li>}
                {!!comparison.options_removed.length && <li>Options removed: {comparison.options_removed.map(o => o.title).join(', ')}</li>}
              </ul>
            </div>
          </div>

          <div className="recheck-box">
            <h4>What needs human rechecking</h4>
            <ul>
              {comparison.recheck_items.map((item, index) => <li key={index}>{item}</li>)}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}

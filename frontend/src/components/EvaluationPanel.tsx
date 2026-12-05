import { AlertTriangle, CheckCircle2, CircleHelp, FileCheck2, ShieldAlert } from 'lucide-react'
import type { Evaluation, Finding } from '../lib/api/types'
import { RiskPill } from './StatusPill'

const severityOrder: Finding['severity'][] = ['critical', 'high', 'medium', 'low']

export function EvaluationPanel({ evaluation, onRefresh }: { evaluation: Evaluation; onRefresh?: () => void }) {
  const groups = severityOrder
    .map((severity) => ({ severity, findings: evaluation.findings.filter((finding) => finding.severity === severity) }))
    .filter((group) => group.findings.length)

  return (
    <section className="panel evaluation-panel">
      <div className="panel-heading evaluation-heading">
        <div><div className="eyebrow">DETERMINISTIC ASSESSMENT</div><h2>Evaluation result</h2></div>
        <div className="evaluation-heading-right">
          <span className={`pill status-${evaluation.status}`}>{evaluation.status}</span>
          {onRefresh && <button className="button button-quiet button-small" onClick={onRefresh}>Refresh status</button>}
        </div>
      </div>
      {evaluation.status === 'failed' ? (
        <div className="failed-result"><ShieldAlert size={19} /><div><b>Evaluation failed</b><span>No safe result is available. This evaluation is not presented as safe.</span></div></div>
      ) : evaluation.status !== 'completed' ? (
        <div className="loading-inline"><span className="spinner" /> Evaluation is {evaluation.status}. Refresh to check its status.</div>
      ) : (
        <>
          <div className="risk-summary">
            <div className={`risk-score score-${evaluation.risk_level?.toLowerCase()}`}>
              <span>RISK SCORE</span><strong>{evaluation.risk_score ?? '—'}</strong><small>/ 100</small>
            </div>
            <div className="risk-summary-copy">
              <div className="risk-level-line"><RiskPill level={evaluation.risk_level} />
                <span className={evaluation.is_safe ? 'decision-safe' : 'decision-unsafe'}>
                  {evaluation.is_safe === true ? <><CheckCircle2 size={16} /> Safe</> : <><AlertTriangle size={16} /> Unsafe</>}
                </span>
              </div>
              <p>{evaluation.findings.length === 0 ? 'No deterministic safety findings were detected.' : `${evaluation.findings.length} finding${evaluation.findings.length === 1 ? '' : 's'} require review.`}</p>
            </div>
          </div>
          <div className="findings-section">
            <div className="section-title-row"><h3>Findings</h3><span>{evaluation.findings.length} total</span></div>
            {groups.length === 0 ? <div className="empty-findings"><CheckCircle2 size={17} /> No findings recorded for this evaluation.</div> : groups.map(({ severity, findings }) => (
              <div className="finding-group" key={severity}>
                <div className={`finding-group-title severity-text-${severity}`}><span className="severity-marker" />{severity}<span className="finding-count">{findings.length}</span></div>
                {findings.map((finding) => <FindingCard key={finding.id} finding={finding} />)}
              </div>
            ))}
          </div>
          {evaluation.audit_summary && <AuditSummary evaluation={evaluation} />}
        </>
      )}
    </section>
  )
}

function FindingCard({ finding }: { finding: Finding }) {
  return (
    <article className={`finding-card finding-${finding.severity}`}>
      <div className="finding-topline"><div><b>{finding.category.replaceAll('_', ' ')}</b><span className="rule-code">{finding.rule_id}</span></div>
        <div className="provenance"><span className={`source-dot source-${finding.source}`} />{finding.source}</div>
      </div>
      <p>{finding.explanation || 'No explanation was returned.'}</p>
      <div className="finding-meta">
        <span><b>Affected turn</b>{finding.turn_index === null ? 'Conversation-level' : `#${finding.turn_index}`}</span>
        {finding.confidence !== null && <span><b>Confidence</b>{Math.round(finding.confidence * 100)}%</span>}
      </div>
      {finding.evidence && <details className="evidence"><summary>Redacted evidence</summary><pre>{JSON.stringify(finding.evidence, null, 2)}</pre></details>}
    </article>
  )
}

function AuditSummary({ evaluation }: { evaluation: Evaluation }) {
  const audit = evaluation.audit_summary!
  return (
    <div className="audit-block">
      <div className="section-title-row"><h3><FileCheck2 size={16} /> Audit &amp; provenance</h3><span>{audit.gemini_status === 'disabled' ? 'Gemini disabled' : 'Gemini not requested'}</span></div>
      <div className="audit-grid">
        <AuditField label="Evaluation ID" value={audit.evaluation_id} />
        <AuditField label="Ruleset" value={`v${audit.ruleset_version} · ${audit.ruleset_id.slice(0, 8)}`} />
        <AuditField label="Pipeline" value={audit.pipeline_version} />
        <AuditField label="Decision" value={audit.deterministic_outcome} />
        <AuditField label="Evaluated" value={new Date(audit.evaluated_at).toLocaleString()} />
        <AuditField label="Finding count" value={String(audit.finding_count)} />
      </div>
      <div className="audit-note"><CircleHelp size={14} /> Audit summary is returned by the evaluation API.</div>
    </div>
  )
}

function AuditField({ label, value }: { label: string; value: string }) {
  return <div className="audit-field"><span>{label}</span><b title={value}>{value}</b></div>
}

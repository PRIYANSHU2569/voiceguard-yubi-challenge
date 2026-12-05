import type { Evaluation } from '../lib/api/types'

export function RiskPill({ level }: { level: string | null | undefined }) {
  const normalized = level?.toLowerCase() ?? 'unknown'
  return <span className={`pill risk-${normalized}`}>{level ?? 'Pending'}</span>
}

export function EvaluationStatus({ evaluation }: { evaluation?: Evaluation }) {
  if (!evaluation) return <span className="status-muted"><span className="status-dot" />Not evaluated here</span>
  if (evaluation.status === 'failed') return <span className="pill risk-failed">Evaluation failed</span>
  if (evaluation.status !== 'completed') return <span className="pill risk-pending">{evaluation.status}</span>
  return <RiskPill level={evaluation.risk_level} />
}

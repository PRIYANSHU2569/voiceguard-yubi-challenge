import { useEffect, useMemo, useState } from 'react'
import { AlertOctagon, ArrowRight, AudioLines, ClipboardList, MessageSquare, ShieldCheck, ShieldX, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { ConversationSummary, Evaluation } from '../lib/api/types'
import { api } from '../lib/api/client'
import { readableError } from '../lib/api/errors'
import { EvaluationStatus } from '../components/StatusPill'
import { MetricCard } from '../components/MetricCard'

export function DashboardPage({ evaluations, evaluationIds }: {
  evaluations: Record<string, Evaluation>
  evaluationIds: Record<string, string>
}) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    api.listConversations({ limit: 8 }).then((page) => {
      if (active) { setConversations(page.items); setError('') }
    }).catch((reason: unknown) => {
      if (active) setError(readableError(reason))
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  const tracked = useMemo(() => Object.values(evaluations), [evaluations])
  const criticalCount = tracked.reduce((count, evaluation) => count + evaluation.findings.filter((finding) => finding.severity === 'critical').length, 0)
  const highCount = tracked.reduce((count, evaluation) => count + evaluation.findings.filter((finding) => finding.severity === 'high').length, 0)
  const completed = tracked.filter((evaluation) => evaluation.status === 'completed')
  const safeCount = completed.filter((evaluation) => evaluation.is_safe === true).length
  const unsafeCount = completed.filter((evaluation) => evaluation.is_safe === false).length

  return (
    <>
      <div className="page-heading">
        <div><div className="eyebrow">SAFETY OPERATIONS</div><h1>Overview</h1><p>Monitor conversation safety and inspect deterministic evaluation results.</p></div>
        <Link className="button button-primary" to="/conversations/new"><MessageSquare size={16} /> New conversation</Link>
      </div>
      <div className="notice-banner"><div className="notice-icon"><Sparkles size={17} /></div><div><b>Deterministic evaluation is ready</b><span>Conversation checks run locally in the VoiceGuard backend. Gemini is not required.</span></div><span className="notice-mode">DEMO READY</span></div>

      <div className="section-title-row dashboard-section-title"><div><h2>Workspace snapshot</h2><p>Live conversation data and evaluations tracked by this browser.</p></div></div>
      <div className="metric-grid">
        <MetricCard label="Total conversations" value="—" note="Total count is not exposed by the API" icon={MessageSquare} />
        <MetricCard label="Total evaluations" value="—" note="Evaluation history endpoint unavailable" icon={ClipboardList} />
        <MetricCard label="Safe · tracked" value={safeCount} note={`Of ${completed.length} completed evaluations tracked here`} icon={ShieldCheck} tone="green" />
        <MetricCard label="Unsafe · tracked" value={unsafeCount} note={`Of ${completed.length} completed evaluations tracked here`} icon={ShieldX} tone="red" />
        <MetricCard label="Critical findings" value={criticalCount} note="Tracked evaluations in this browser" icon={AlertOctagon} tone="red" />
        <MetricCard label="High findings" value={highCount} note="Tracked evaluations in this browser" icon={AlertOctagon} tone="amber" />
      </div>

      <section className="panel recent-panel">
        <div className="panel-heading"><div><div className="eyebrow">LATEST ACTIVITY</div><h2>Recent conversations</h2></div><Link to="/conversations" className="text-link">All conversations <ArrowRight size={15} /></Link></div>
        {error && <div className="inline-error">{error}</div>}
        {loading ? <div className="loading-state"><span className="spinner" /> Loading conversations…</div> : conversations.length === 0 ? (
          <div className="empty-state"><div className="empty-icon"><AudioLines size={22} /></div><h3>No conversations yet</h3><p>Create a conversation to start the safety review workflow.</p><Link to="/conversations/new" className="button button-primary">Create conversation <ArrowRight size={15} /></Link></div>
        ) : <RecentTable rows={conversations} evaluationIds={evaluationIds} evaluations={evaluations} />}
      </section>
      <div className="footnote"><ShieldCheck size={14} /> Global evaluation totals are unavailable because the current API has no evaluation list or dashboard aggregate endpoint.</div>
    </>
  )
}

export function RecentTable({ rows, evaluationIds, evaluations }: {
  rows: ConversationSummary[]
  evaluationIds: Record<string, string>
  evaluations: Record<string, Evaluation>
}) {
  return <div className="table-wrap"><table><thead><tr><th>CONVERSATION</th><th>SOURCE</th><th>TURNS</th><th>CREATED</th><th>SAFETY STATUS</th><th /></tr></thead><tbody>
    {rows.map((conversation) => {
      const evaluation = evaluations[evaluationIds[conversation.id]]
      return <tr key={conversation.id}>
        <td><Link className="conversation-name" to={`/conversations/${conversation.id}`}>{conversation.external_id || `Conversation ${conversation.id.slice(0, 8)}`}</Link><span className="table-subtext">{conversation.id.slice(0, 18)}</span></td>
        <td><span className="source-tag">{conversation.source}</span></td>
        <td>{conversation.turn_count}</td>
        <td>{new Date(conversation.created_at).toLocaleDateString()}</td>
        <td><EvaluationStatus evaluation={evaluation} /></td>
        <td><Link className="icon-link" to={`/conversations/${conversation.id}`} aria-label="Open conversation"><ArrowRight size={16} /></Link></td>
      </tr>
    })}
  </tbody></table></div>
}

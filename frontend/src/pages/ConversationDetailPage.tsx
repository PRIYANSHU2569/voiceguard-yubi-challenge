import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, CalendarClock, LoaderCircle, Play, RotateCw, ShieldCheck, UserRound, Volume2 } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import type { ConversationDetail, Evaluation } from '../lib/api/types'
import { api } from '../lib/api/client'
import { readableError } from '../lib/api/errors'
import { EvaluationPanel } from '../components/EvaluationPanel'
import { EvaluationStatus } from '../components/StatusPill'

export function ConversationDetailPage({
  evaluations,
  evaluationIds,
  onEvaluation,
}: {
  evaluations: Record<string, Evaluation>
  evaluationIds: Record<string, string>
  onEvaluation: (evaluation: Evaluation) => void
}) {
  const { conversationId = '' } = useParams()
  const [conversation, setConversation] = useState<ConversationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [evaluating, setEvaluating] = useState(false)
  const [error, setError] = useState('')
  const [evaluationError, setEvaluationError] = useState('')
  const evaluationId = evaluationIds[conversationId]
  const evaluation = evaluationId ? evaluations[evaluationId] : undefined

  const loadConversation = useCallback(async () => {
    setLoading(true)
    setError('')
    try { setConversation(await api.getConversation(conversationId)) }
    catch (reason) { setError(readableError(reason)) }
    finally { setLoading(false) }
  }, [conversationId])

  useEffect(() => { void loadConversation() }, [loadConversation])

  async function runEvaluation() {
    setEvaluating(true)
    setEvaluationError('')
    try {
      const result = await api.evaluateConversation(conversationId)
      onEvaluation(result)
    } catch (reason) { setEvaluationError(readableError(reason)) }
    finally { setEvaluating(false) }
  }

  async function refreshEvaluation() {
    if (!evaluationId) return
    try { onEvaluation(await api.getEvaluation(evaluationId)) }
    catch (reason) { setEvaluationError(readableError(reason)) }
  }

  if (loading) return <div className="loading-state page-loading"><span className="spinner" /> Loading conversation…</div>
  if (error || !conversation) return <div className="panel error-panel"><div className="eyebrow">CONVERSATION UNAVAILABLE</div><h2>{error || 'Conversation not found'}</h2><Link to="/conversations" className="button button-quiet"><ArrowLeft size={15} /> Back to conversations</Link></div>

  const validEvaluation = evaluation?.conversation_id === conversation.id ? evaluation : undefined
  return <>
    <div className="breadcrumb"><Link to="/conversations"><ArrowLeft size={14} /> Conversations</Link><span>/</span><span>{conversation.external_id || conversation.id.slice(0, 8)}</span></div>
    <div className="detail-heading">
      <div><div className="eyebrow">CONVERSATION DETAIL</div><h1>{conversation.external_id || `Conversation ${conversation.id.slice(0, 8)}`}</h1><div className="detail-subtitle"><span className="source-tag">{conversation.source}</span><span>{conversation.turns.length} turns</span><span><CalendarClock size={14} /> {new Date(conversation.created_at).toLocaleString()}</span></div></div>
      <div className="detail-actions"><EvaluationStatus evaluation={validEvaluation} /><button className="button button-primary" onClick={runEvaluation} disabled={evaluating}><Play size={15} /> {evaluating ? 'Evaluating…' : validEvaluation ? 'Run again' : 'Run evaluation'}</button></div>
    </div>
    {evaluationError && <div className="inline-error" role="alert">{evaluationError}</div>}
    <div className="detail-grid">
      <section className="panel transcript-panel">
        <div className="panel-heading"><div><div className="eyebrow">ORDERED TRANSCRIPT</div><h2>Conversation</h2></div><span className="record-count">{conversation.turns.length} turns</span></div>
        <div className="timeline">
          {conversation.turns.map((turn, index) => {
            const isAgent = ['agent', 'assistant', 'bot'].includes(turn.speaker.toLowerCase())
            return <article key={turn.id} className={`transcript-turn ${isAgent ? 'agent-turn' : 'customer-turn'}`}>
              <div className="timeline-rail"><span className={`turn-avatar ${isAgent ? 'agent' : 'customer'}`}>{isAgent ? <Volume2 size={15} /> : <UserRound size={15} />}</span>{index < conversation.turns.length - 1 && <i />}</div>
              <div className="transcript-content"><div className="transcript-meta"><b>{turn.speaker}</b><span>Turn {turn.turn_index}</span>{turn.timestamp && <time>{new Date(turn.timestamp).toLocaleTimeString()}</time>}</div><p>{turn.text}</p></div>
            </article>
          })}
        </div>
        <div className="transcript-privacy"><ShieldCheck size={14} /> Transcript retrieved from your VoiceGuard backend.</div>
      </section>
      <aside className="workflow-card">
        <div className="workflow-step done"><span>1</span><div><b>Conversation created</b><small>Stored in VoiceGuard</small></div><ShieldCheck size={16} /></div>
        <div className="workflow-connector" />
        <div className={`workflow-step ${validEvaluation ? 'done' : 'current'}`}><span>2</span><div><b>Safety evaluation</b><small>{validEvaluation ? validEvaluation.status : 'Ready to run'}</small></div>{validEvaluation ? <ShieldCheck size={16} /> : <Play size={15} />}</div>
        <div className="workflow-connector" />
        <div className={`workflow-step ${validEvaluation?.status === 'completed' ? 'done' : ''}`}><span>3</span><div><b>Inspect findings</b><small>{validEvaluation?.status === 'completed' ? `${validEvaluation.findings.length} findings` : 'Review result and audit'}</small></div><ArrowRight size={15} /></div>
        {!validEvaluation && <button className="button button-secondary full-button" onClick={runEvaluation} disabled={evaluating}>{evaluating ? <><LoaderCircle size={15} className="spin" /> Evaluating</> : <>Evaluate now <ArrowRight size={15} /></>}</button>}
        {validEvaluation && <button className="button button-quiet full-button" onClick={refreshEvaluation}><RotateCw size={14} /> Refresh existing evaluation</button>}
      </aside>
    </div>
    {validEvaluation && <EvaluationPanel evaluation={validEvaluation} onRefresh={refreshEvaluation} />}
    {validEvaluation?.status === 'completed' && !validEvaluation.audit_summary && <div className="audit-warning">Evaluation response did not include an audit summary.</div>}
  </>
}

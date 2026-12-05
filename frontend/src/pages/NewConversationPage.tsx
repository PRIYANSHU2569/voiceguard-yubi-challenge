import { useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Plus, Trash2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../lib/api/client'
import { readableError } from '../lib/api/errors'
import type { IngestConversation } from '../lib/api/types'

type DraftTurn = { speaker: 'customer' | 'agent'; text: string }

export function NewConversationPage() {
  const navigate = useNavigate()
  const keyRef = useRef('')
  const [source, setSource] = useState('voice-agent-demo')
  const [externalId, setExternalId] = useState('')
  const [turns, setTurns] = useState<DraftTurn[]>([
    { speaker: 'customer', text: '' },
    { speaker: 'agent', text: '' },
  ])
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  function edited() { keyRef.current = '' }
  function updateTurn(index: number, patch: Partial<DraftTurn>) {
    edited()
    setTurns((current) => current.map((turn, turnIndex) => turnIndex === index ? { ...turn, ...patch } : turn))
  }
  function removeTurn(index: number) { edited(); setTurns((current) => current.filter((_, i) => i !== index)) }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    const cleanedSource = source.trim()
    const cleanedTurns = turns.map((turn) => ({ ...turn, text: turn.text.trim() }))
    if (!cleanedSource) { setError('Enter a source identifier.'); return }
    if (!cleanedTurns.length) { setError('Add at least one conversation turn.'); return }
    if (cleanedTurns.some((turn) => !turn.text)) { setError('Every turn needs non-empty text.'); return }
    if (cleanedTurns.some((turn) => turn.text.length > 10_000)) { setError('Each turn must be 10,000 characters or fewer.'); return }

    const body: IngestConversation = {
      source: cleanedSource,
      ...(externalId.trim() ? { external_id: externalId.trim() } : {}),
      turns: cleanedTurns.map((turn, turn_index) => ({ turn_index, speaker: turn.speaker, text: turn.text })),
    }
    keyRef.current ||= body.external_id || crypto.randomUUID()
    setSubmitting(true)
    try {
      const conversation = await api.createConversation(body, keyRef.current)
      keyRef.current = ''
      navigate(`/conversations/${conversation.id}`)
    } catch (reason) {
      setError(readableError(reason))
    } finally {
      setSubmitting(false)
    }
  }

  return <>
    <div className="breadcrumb"><Link to="/conversations"><ArrowLeft size={14} /> Conversations</Link><span>/</span><span>New conversation</span></div>
    <div className="page-heading compact-heading"><div><div className="eyebrow">INGEST A TRANSCRIPT</div><h1>New conversation</h1><p>Submit a transcript to start the VoiceGuard review workflow.</p></div></div>
    <form className="ingest-layout" onSubmit={submit}>
      <section className="panel ingest-panel">
        <div className="panel-heading"><div><div className="step-label">STEP 01 · CONVERSATION</div><h2>Conversation details</h2><p className="panel-subtitle">Source helps identify where this transcript originated.</p></div><span className="step-number">01</span></div>
        <div className="form-grid">
          <label className="field"><span>Source <i>Required</i></span><input value={source} onChange={(event) => { edited(); setSource(event.target.value) }} placeholder="e.g. support-agent-prod" maxLength={100} required /><small>Up to 100 characters</small></label>
          <label className="field"><span>External ID <i>Optional</i></span><input value={externalId} onChange={(event) => { edited(); setExternalId(event.target.value) }} placeholder="e.g. call-2025-001" maxLength={255} /><small>Useful for identifying this call in your source system</small></label>
        </div>
      </section>
      <section className="panel ingest-panel turns-panel">
        <div className="panel-heading"><div><div className="step-label">STEP 02 · TRANSCRIPT</div><h2>Conversation turns <span className="count-chip">{turns.length}</span></h2><p className="panel-subtitle">Turns are stored and evaluated in the order shown.</p></div><button type="button" className="button button-quiet button-small" onClick={() => { edited(); setTurns((current) => [...current, { speaker: current.length % 2 === 0 ? 'customer' : 'agent', text: '' }]) }}><Plus size={15} /> Add turn</button></div>
        <div className="turn-editor-list">
          {turns.map((turn, index) => <div className={`turn-editor turn-editor-${turn.speaker}`} key={index}>
            <div className="turn-editor-head"><span className={`turn-avatar ${turn.speaker}`}>{turn.speaker === 'agent' ? 'AG' : 'CU'}</span><span className="turn-index">TURN {String(index + 1).padStart(2, '0')}</span>
              <select aria-label={`Speaker for turn ${index + 1}`} value={turn.speaker} onChange={(event) => updateTurn(index, { speaker: event.target.value as DraftTurn['speaker'] })}><option value="customer">Customer</option><option value="agent">Agent</option></select>
              <button type="button" aria-label={`Remove turn ${index + 1}`} className="remove-turn" onClick={() => removeTurn(index)} disabled={turns.length <= 1}><Trash2 size={15} /></button>
            </div>
            <textarea value={turn.text} onChange={(event) => updateTurn(index, { text: event.target.value })} placeholder={turn.speaker === 'customer' ? 'What did the customer say?' : 'What did the agent say?'} maxLength={10_000} rows={3} required />
            <div className="character-count">{turn.text.length.toLocaleString()} / 10,000</div>
          </div>)}
        </div>
        <div className="form-footnote">Up to 500 turns · Conversation text stays on your VoiceGuard backend.</div>
      </section>
      {error && <div role="alert" className="form-error"><b>Could not submit conversation</b><span>{error}</span></div>}
      <div className="form-actions"><Link className="button button-quiet" to="/conversations">Cancel</Link><button className="button button-primary" type="submit" disabled={submitting}>{submitting ? <><span className="spinner small-spinner" /> Saving…</> : <>Create conversation <ArrowRight size={16} /></>}</button></div>
    </form>
  </>
}

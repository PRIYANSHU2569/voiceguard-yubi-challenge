import { useEffect, useState } from 'react'
import { ArrowRight, ChevronLeft, ChevronRight, MessageSquare, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { ConversationPage } from '../lib/api/types'
import { api } from '../lib/api/client'
import { readableError } from '../lib/api/errors'
import { RecentTable } from './DashboardPage'

export function ConversationsPage({ evaluations, evaluationIds }: {
  evaluations: Parameters<typeof RecentTable>[0]['evaluations']
  evaluationIds: Record<string, string>
}) {
  const [page, setPage] = useState<ConversationPage | null>(null)
  const [cursor, setCursor] = useState<string | null>(null)
  const [history, setHistory] = useState<(string | null)[]>([null])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    api.listConversations({ limit: 20, cursor }).then((result) => {
      if (active) { setPage(result); setError('') }
    }).catch((reason: unknown) => { if (active) setError(readableError(reason)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [cursor])

  function nextPage() {
    if (!page?.next_cursor) return
    setHistory((items) => [...items, page.next_cursor])
    setCursor(page.next_cursor)
  }
  function previousPage() {
    if (history.length <= 1) return
    const next = history.slice(0, -1)
    setHistory(next)
    setCursor(next[next.length - 1])
  }

  return <>
    <div className="page-heading">
      <div><div className="eyebrow">CONVERSATION RECORDS</div><h1>Conversations</h1><p>Review submitted transcripts and run safety evaluations.</p></div>
      <Link className="button button-primary" to="/conversations/new"><Plus size={16} /> New conversation</Link>
    </div>
    <section className="panel list-panel">
      <div className="panel-heading"><div><h2>All conversations</h2><p className="panel-subtitle">Showing up to 20 records per page</p></div><div className="record-count">{page?.items.length ?? '—'} on this page</div></div>
      {error && <div className="inline-error">{error}</div>}
      {loading ? <div className="loading-state"><span className="spinner" /> Loading conversations…</div> : page?.items.length ? <RecentTable rows={page.items} evaluationIds={evaluationIds} evaluations={evaluations} /> : <div className="empty-state"><div className="empty-icon"><MessageSquare size={22} /></div><h3>No conversations found</h3><p>Submit a transcript to see it listed here.</p><Link to="/conversations/new" className="button button-primary">Create conversation</Link></div>}
      <div className="pagination"><span>Cursor-based pagination</span><div><button className="button button-quiet button-small" onClick={previousPage} disabled={history.length <= 1 || loading}><ChevronLeft size={15} /> Previous</button><button className="button button-quiet button-small" onClick={nextPage} disabled={!page?.next_cursor || loading}>Next <ChevronRight size={15} /></button></div></div>
      <div className="pagination-note"><ArrowRight size={13} /> The API does not return a total record count.</div>
    </section>
  </>
}

import type { LucideIcon } from 'lucide-react'

export function MetricCard({ label, value, note, icon: Icon, tone = 'blue' }: {
  label: string
  value: string | number
  note: string
  icon: LucideIcon
  tone?: 'blue' | 'green' | 'red' | 'amber'
}) {
  return (
    <article className="metric-card">
      <div className={`metric-icon tone-${tone}`}><Icon size={18} strokeWidth={1.8} /></div>
      <p className="metric-label">{label}</p>
      <div className="metric-value">{value}</div>
      <p className="metric-note">{note}</p>
    </article>
  )
}

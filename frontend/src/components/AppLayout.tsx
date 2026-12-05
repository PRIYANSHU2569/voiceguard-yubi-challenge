import { Activity, AudioLines, ChevronRight, LayoutDashboard, MessageSquareText, Plus, ShieldCheck } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { API_BASE_URL } from '../lib/api/client'

const navItems = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/conversations', label: 'Conversations', icon: MessageSquareText },
]

export function AppLayout() {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink to="/" className="brand">
          <div className="brand-mark"><AudioLines size={21} /></div>
          <span>voiceguard<span className="brand-period">.</span><small>SAFETY CONSOLE</small></span>
        </NavLink>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="side-nav">
          {navItems.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
              <Icon size={17} strokeWidth={1.8} /><span>{label}</span>{to === '/conversations' && <ChevronRight className="nav-chevron" size={15} />}
            </NavLink>
          ))}
        </nav>
        <NavLink to="/conversations/new" className="sidebar-create"><Plus size={17} /> New conversation</NavLink>
        <div className="sidebar-spacer" />
        <div className="system-health">
          <div className="health-heading"><Activity size={15} /><span>API CONNECTION</span></div>
          <div className="health-state"><i /> Configured endpoint</div>
          <div className="endpoint" title={API_BASE_URL}>{API_BASE_URL}</div>
        </div>
        <div className="sidebar-footer"><ShieldCheck size={15} /> Deterministic engine active</div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="mobile-brand"><div className="brand-mark"><AudioLines size={19} /></div><b>voiceguard<span className="brand-period">.</span></b></div>
          <nav className="mobile-nav" aria-label="Primary navigation">
            {navItems.map(({ to, label, icon: Icon, end }) => <NavLink key={to} to={to} end={end} className={({ isActive }) => `mobile-nav-link ${isActive ? 'active' : ''}`}><Icon size={14} /><span>{label}</span></NavLink>)}
          </nav>
          <div className="topbar-spacer" />
          <span className="environment-tag"><span /> DEMO WORKSPACE</span>
          <div className="avatar">VG</div>
        </header>
        <div className="page-container"><Outlet /></div>
        <footer className="page-footer"><span>VOICEGUARD SAFETY &amp; INVARIANT VERIFICATION</span><span>Deterministic evaluation · Gemini optional</span></footer>
      </main>
    </div>
  )
}

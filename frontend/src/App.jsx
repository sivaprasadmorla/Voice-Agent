import {
  AudioLines, BookOpen, CalendarDays, LayoutDashboard, Menu, MessageSquare, Mic,
  Moon, Settings as SettingsIcon, Sun, Users, Workflow, X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useResource } from './hooks/useResource'
import Appointments from './pages/Appointments'
import Assistant from './pages/Assistant'
import Dashboard from './pages/Dashboard'
import Knowledge from './pages/Knowledge'
import { Automation, Conversations, Customers } from './pages/Records'
import Settings from './pages/Settings'
import { request } from './services/api'
import { DEFAULT_ZONE } from './utils/format'

const groups = [
  { title: 'Workspace', links: [
    ['overview', 'Overview', LayoutDashboard], ['assistant', 'Test receptionist', Mic],
    ['appointments', 'Appointments', CalendarDays], ['conversations', 'Conversations', MessageSquare],
    ['customers', 'Customers', Users],
  ] },
  { title: 'Manage', links: [
    ['knowledge', 'Business knowledge', BookOpen], ['automation', 'Automation', Workflow], ['settings', 'Settings', SettingsIcon],
  ] },
]
const sections = Object.fromEntries(groups.flatMap(group => group.links.map(([key, label]) => [key, label])))
const readView = () => {
  const page = window.location.hash.slice(1)
  return Object.hasOwn(sections, page) ? page : 'overview'
}
const loadHealth = signal => request('/health', { signal })
const loadOverview = signal => request('/admin/overview', { signal })

export default function App() {
  const [page, setPage] = useState(readView)
  const [menu, setMenu] = useState(false)
  const [dark, setDark] = useState(() => localStorage.getItem('voicedesk-theme') === 'dark')
  const [muted, setMuted] = useState(() => localStorage.getItem('voicedesk-muted') === '1')
  const health = useResource(loadHealth)
  const overview = useResource(loadOverview)
  const zone = overview.data?.timezone || DEFAULT_ZONE
  const business = health.data?.business || overview.data?.business_name || 'VoiceDesk workspace'
  const initial = business.split(' ').slice(0, 2).map(word => word[0]).join('').toUpperCase()

  useEffect(() => {
    function navigate() {
      setPage(readView())
      setMenu(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#11111c' : '#f6f7fb')
    localStorage.setItem('voicedesk-theme', dark ? 'dark' : 'light')
  }, [dark])

  useEffect(() => { localStorage.setItem('voicedesk-muted', muted ? '1' : '0') }, [muted])
  const reloadOverview = overview.reload
  useEffect(() => {
    if (page !== 'overview' || !health.data?.phone_configured) return
    reloadOverview()
    const timer = setInterval(reloadOverview, 10000)
    return () => clearInterval(timer)
  }, [page, health.data?.phone_configured, reloadOverview])
  useEffect(() => {
    if (!menu) return
    const escape = event => { if (event.key === 'Escape') setMenu(false) }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [menu])

  function refresh() { health.reload(); overview.reload() }

  return <div className="shell">
    <a className="skip-link" href="#main-content" onClick={event => {
      event.preventDefault()
      document.getElementById('main-content').focus()
    }}>Skip to content</a>
    {menu && <button className="menu-backdrop" aria-label="Close navigation" onClick={() => setMenu(false)} />}
    <aside id="navigation" className={'sidebar' + (menu ? ' sidebar-open' : '')}>
      <div className="sidebar-header">
        <a className="brand" href="#overview"><span className="brand-icon"><AudioLines size={22} strokeWidth={2.1} /></span>
          <span><strong>VoiceDesk<span> AI</span></strong><small>Front desk workspace</small></span>
        </a>
        <button className="icon-button mobile-only" onClick={() => setMenu(false)} aria-label="Close navigation"><X size={20} /></button>
      </div>
      <nav className="site-nav" aria-label="Primary navigation">
        {groups.map(group => <div className="nav-group" key={group.title}>
          <div className="nav-caption">{group.title}</div>
          {group.links.map(([key, label, Icon]) => <a key={key} onClick={() => setMenu(false)}
            className={page === key ? 'nav-link active' : 'nav-link'} href={'#' + key} aria-current={page === key ? 'page' : undefined}>
            <Icon size={18} strokeWidth={1.8} /><span>{label}</span>
          </a>)}
        </div>)}
      </nav>
      <div className="sidebar-footer"><span className="workspace-avatar">{initial}</span>
        <div><strong title={business}>{business}</strong><span>Clinic workspace</span></div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar">
        <div className="topbar-left">
          <button className="icon-button mobile-only" aria-controls="navigation" aria-expanded={menu} aria-label="Open navigation" onClick={() => setMenu(!menu)}><Menu size={22} /></button>
          <span className="crumb-root">Workspace</span><span className="crumb-separator">/</span><strong>{sections[page]}</strong>
        </div>
        <div className="topbar-right">
          <span className="instance" title={health.error || 'Local VoiceDesk instance'}><i className={health.data && !health.error ? 'status-dot online' : 'status-dot'} />{health.error ? 'API offline' : health.data ? 'Local instance' : 'Connecting'}</span>
          <button className="icon-button theme-button" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} title={dark ? 'Light mode' : 'Dark mode'} onClick={() => setDark(!dark)}>{dark ? <Sun size={19} /> : <Moon size={18} />}</button>
        </div>
      </header>
      <main className="content" id="main-content" tabIndex={-1}>
        {page === 'overview' && <Dashboard overview={overview} health={health} />}
        <section hidden={page !== 'assistant'}>
          <Assistant active={page === 'assistant'} health={health} muted={muted} setMuted={setMuted} onTurn={overview.reload} />
        </section>
        {page === 'appointments' && <Appointments zone={zone} onChanged={overview.reload} />}
        {page === 'conversations' && <Conversations zone={zone} />}
        {page === 'customers' && <Customers zone={zone} />}
        {page === 'knowledge' && <Knowledge onSave={refresh} />}
        {page === 'automation' && <Automation zone={zone} health={health} />}
        {page === 'settings' && <Settings health={health} overview={overview} dark={dark} setDark={setDark} muted={muted} setMuted={setMuted} />}
      </main>
    </div>
  </div>
}

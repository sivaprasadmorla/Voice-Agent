import { Activity, AudioLines, CalendarCheck, CalendarDays, CircleHelp, Clock3, MessageSquare, Phone, Workflow } from 'lucide-react'
import { Empty, ErrorNotice, Loading, PageHeading, Tag, Waveform } from '../components/ui'
import { DEFAULT_ZONE, displayDate, displayTime, interval, niceLabel } from '../utils/format'

const metrics = [
  { key: 'total_conversations', label: 'Conversations', note: 'Sessions with a response', icon: MessageSquare, color: 'violet' },
  { key: 'confirmed_appointments', label: 'Confirmed appointments', note: 'Currently confirmed', icon: CalendarCheck, color: 'mint' },
  { key: 'pending_enquiries', label: 'Pending enquiries', note: 'Booking or staff follow-up', icon: Clock3, color: 'amber' },
  { key: 'unresolved_conversations', label: 'Unresolved conversations', note: 'Latest topic unsupported', icon: CircleHelp, color: 'rose' },
]

export default function Dashboard({ overview, health }) {
  const data = overview.data
  const zone = data?.timezone || DEFAULT_ZONE
  const runtime = health.error ? null : health.data
  const now = new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: zone }).format(new Date())
  return <>
    <PageHeading title="Overview" description={data?.business_name || 'Your front desk workspace'}>
      <span className="date-chip"><CalendarDays size={17} />{now}</span>
    </PageHeading>
    <section className="dashboard-hero">
      <div className="hero-copy">
        <div className="hero-kicker"><span className="status-dot" />{runtime ? (runtime.phone_configured ? 'Phone webhook configured' : 'Phone setup required') : 'Checking phone setup'}</div>
        <h2>Your AI<br />phone receptionist</h2>
        <p>Answer incoming calls using your business knowledge.</p>
        {runtime?.phone_configured
          ? <a className="button hero-button" href="#conversations"><Phone size={17} /> View conversations</a>
          : <a className="button hero-button" href="#settings"><Phone size={17} /> Set up incoming calls</a>}
      </div>
      <div className="hero-visual"><div className="hero-grid" /><Waveform /></div>
    </section>
    <ErrorNotice text={overview.error} retry={overview.reload} />
    <section className="metrics-grid" aria-label="Key figures">
      {metrics.map(({ key, label, note, icon: Icon, color }) => <article className="card metric" key={key}>
        <span className={'metric-icon ' + color}><Icon size={19} strokeWidth={1.8} /></span>
        <div className="metric-label">{label}</div>
        <div className="metric-number">{data ? data.metrics[key].toLocaleString() : '—'}</div>
        <div className="metric-note">{note}</div>
      </article>)}
    </section>
    <div className="overview-grid">
      <section className="card dashboard-list">
        <div className="card-heading"><div><h2>Upcoming appointments</h2><p>Confirmed bookings in clinic time</p></div><a className="text-button" href="#appointments">Calendar</a></div>
        {overview.loading && !data ? <Loading /> : data?.upcoming.length ? <ul className="list divide">
          {data.upcoming.map(item => <li key={item.reference} className="list-row">
            <span className="row-icon violet"><CalendarCheck size={17} /></span>
            <div><strong>{item.service_name}</strong><span>{item.customer_name} · {displayDate(item.starts_at, zone)}</span></div>
            <time>{displayTime(item.starts_at, zone)}</time>
          </li>)}
        </ul> : <Empty title="No upcoming appointments" description="Confirmed bookings will appear here." />}
      </section>
      <section className="card dashboard-list">
        <div className="card-heading"><div><h2>Recent conversations</h2><p>Latest receptionist activity</p></div><a className="text-button" href="#conversations">View history</a></div>
        {overview.loading && !data ? <Loading /> : data?.activity.length ? <ul className="list divide">
          {data.activity.map(item => <li key={item.id} className="list-row">
            <span className="row-icon violet">{item.last_mode === 'phone' ? <Phone size={17} /> : item.last_mode === 'voice' ? <AudioLines size={17} /> : <MessageSquare size={17} />}</span>
            <div><strong>{item.last_mode === 'phone' && item.last_topic === 'greeting' ? 'Incoming call' : item.excerpt || niceLabel(item.last_topic)}</strong><span>{displayDate(item.updated_at, zone)} · {displayTime(item.updated_at, zone)}</span></div>
            <Tag value={item.resolution} />
          </li>)}
        </ul> : <Empty icon={MessageSquare} title="No conversations yet" description="Incoming calls appear here once answered." />}
      </section>
    </div>
    <section className="card performance">
      <div className="card-heading"><div><h2><Activity size={17} /> Response performance</h2><p>{data?.metrics.measured_turns ?? 0} measured turns</p></div><a className="text-button" href="#automation"><Workflow size={16} /> Automation logs</a></div>
      <div className="performance-inner">
        <div><strong>{interval(data?.metrics.average_response_ms)}</strong><span>Average turn response</span></div>
        <div><strong>{interval(data?.metrics.average_transcription_ms)}</strong><span>Average transcription</span></div>
        <div><strong>{interval(data?.metrics.average_synthesis_ms)}</strong><span>Average synthesis</span></div>
      </div>
    </section>
  </>
}

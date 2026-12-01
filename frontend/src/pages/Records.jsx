import { Clock3, History, MessageSquare, RefreshCw, Users, Workflow } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Dialog, Empty, ErrorNotice, Loading, PageHeading, SearchBox, Tag } from '../components/ui'
import { useResource } from '../hooks/useResource'
import { getAll, request } from '../services/api'
import { displayDate, displayTime, interval, niceLabel } from '../utils/format'

const customers = signal => getAll('/customers', signal)
const conversations = signal => getAll('/admin/conversations', signal)
const automation = signal => Promise.all([
  getAll('/automation/jobs', signal), getAll('/automation/executions', signal), getAll('/automation/notifications', signal),
])

function Refresh({ reload, loading }) {
  return <button className="button secondary" onClick={reload} disabled={loading}><RefreshCw size={16} /> Refresh</button>
}

function Table({ headers, children }) {
  return <div className="table-scroll"><table><thead><tr>{headers.map(header => <th key={header} scope="col">{header}</th>)}</tr></thead>
    <tbody>{children}</tbody></table></div>
}

function matches(search, ...values) {
  return values.some(value => String(value || '').toLowerCase().includes(search.trim().toLowerCase()))
}

export function Customers({ zone }) {
  const resource = useResource(customers)
  const [search, setSearch] = useState('')
  const visible = resource.data?.filter(item => matches(search, item.name, item.email, item.id)) || []
  return <>
    <PageHeading title="Customers" description="Contact records from confirmed appointments."><Refresh {...resource} /></PageHeading>
    <ErrorNotice text={resource.error} retry={resource.reload} />
    <section className="card record-panel">
      <div className="record-header"><h2>Customer records</h2><SearchBox value={search} onChange={setSearch} placeholder="Search customers" /></div>
      {resource.loading && !resource.data ? <Loading /> : visible.length ? <Table headers={['Customer', 'Email', 'Added']}>
        {visible.map(item => <tr key={item.id}>
          <td><div className="inline-person"><span className="person-avatar">{item.name?.trim()[0]?.toUpperCase()}</span><strong>{item.name}</strong></div></td>
          <td>{item.email || '—'}</td><td>{displayDate(item.created_at, zone)}</td>
        </tr>)}
      </Table> : <Empty icon={Users} title={search ? 'No matching customers' : 'No customer records yet'} description={search ? 'Try another name or email.' : 'Customers are added when a booking is confirmed.'} />}
    </section>
  </>
}

export function Conversations({ zone }) {
  const resource = useResource(conversations)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('')
  const [selected, setSelected] = useState(null)
  const visible = resource.data?.filter(item =>
    (!filter || filter === item.resolution) && matches(search, item.excerpt, niceLabel(item.last_topic), item.last_mode)
  ) || []
  return <>
    <PageHeading title="Conversations" description="Review phone calls, browser tests, and their latest outcomes."><Refresh {...resource} /></PageHeading>
    <ErrorNotice text={resource.error} retry={resource.reload} />
    <section className="card record-panel">
      <div className="record-header"><h2>Conversation history</h2><div className="filters">
        <SearchBox value={search} onChange={setSearch} placeholder="Search conversations" />
        <select aria-label="Conversation outcome" value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="">All outcomes</option><option value="resolved">Resolved</option><option value="pending">Pending</option><option value="unresolved">Unresolved</option>
        </select>
      </div></div>
      {resource.loading && !resource.data ? <Loading /> : visible.length ? <Table headers={['Conversation', 'Mode', 'Outcome', 'Updated', 'Turns']}>
        {visible.map(item => <tr key={item.id}>
          <td><button className="table-link" onClick={() => setSelected(item.id)}>
            <strong>{item.last_mode === 'phone' && item.last_topic === 'greeting' ? 'Incoming call' : item.excerpt || niceLabel(item.last_topic)}</strong><span>{niceLabel(item.last_topic)}</span>
          </button></td><td>{item.last_mode === 'phone' ? 'Phone call' : niceLabel(item.last_mode)}</td><td><Tag value={item.resolution} /></td>
          <td>{displayDate(item.updated_at, zone)} · {displayTime(item.updated_at, zone)}</td><td>{item.turn_count}</td>
        </tr>)}
      </Table> : <Empty icon={MessageSquare} title={search || filter ? 'No matching conversations' : 'No conversations yet'} description="Sessions with a response appear here." />}
    </section>
    {selected && <ConversationDialog key={selected} id={selected} zone={zone} close={() => setSelected(null)} />}
  </>
}

function ConversationDialog({ id, zone, close }) {
  const load = useCallback(signal => request('/admin/conversations/' + id, { signal }), [id])
  const { data, error, loading, reload } = useResource(load)
  return <Dialog title="Conversation detail" onClose={close}>
    <ErrorNotice text={error} retry={reload} />
    {loading && !data && <Loading />}
    {data && <div className="detail-list">
      {data.turns.map((turn, index) => <article className="detail-turn" key={index}>
        <div className="detail-meta"><Tag value={turn.mode} /><strong>{turn.source === 'knowledge' ? 'Business knowledge' : niceLabel(turn.intent)}</strong><span>{displayTime(turn.created_at, zone)} · {interval(turn.elapsed_ms)}</span></div>
        {turn.transcript == null ? <p>Transcript text is unavailable for this turn.</p> : <>{turn.transcript && <p><strong>{turn.mode === 'phone' ? 'Caller' : 'You'}</strong> {turn.transcript}</p>}<p><strong>VoiceDesk AI</strong> {turn.response}</p></>}
      </article>)}
    </div>}
  </Dialog>
}

const tabs = ['Queue', 'Attempts', 'Notifications']

export function Automation({ zone, health }) {
  const resource = useResource(automation)
  const [tab, setTab] = useState('Queue')
  const [error, setError] = useState('')
  const [retrying, setRetrying] = useState(null)
  const [search, setSearch] = useState('')
  const [jobs, attempts, notifications] = resource.data || [[], [], []]
  const references = Object.fromEntries(jobs.map(job => [job.event_id, job.booking_reference]))
  const visible = {
    Queue: jobs.filter(job => matches(search, job.event_id, job.booking_reference, job.status)),
    Attempts: attempts.filter(item => matches(search, references[item.event_id], item.detail, item.status)),
    Notifications: notifications.filter(item => matches(search, item.title, item.message)),
  }[tab]

  async function retry(eventId) {
    setError('')
    setRetrying(eventId)
    try { await request('/automation/jobs/' + eventId + '/retry', { method: 'POST' }); resource.reload() }
    catch (failure) { setError(failure.message) }
    finally { setRetrying(null) }
  }

  return <>
    <PageHeading title="Automation" description="Track booking notifications and their delivery attempts."><Refresh {...resource} /></PageHeading>
    {health.data && <div className="notice"><Workflow size={18} /><span>{health.data.n8n_configured
      ? 'n8n delivery is configured. The queue records each booking notification.'
      : 'n8n delivery is paused. Confirmed bookings still add jobs to the queue.'}</span></div>}
    <ErrorNotice text={resource.error || error} retry={resource.error ? resource.reload : undefined} />
    <section className="card record-panel">
      <div className="record-header">
        <div className="segments" aria-label="Automation view">{tabs.map(item => <button className={tab === item ? 'selected' : ''} aria-pressed={tab === item} key={item} onClick={() => setTab(item)}>{item}</button>)}</div>
        <SearchBox value={search} onChange={setSearch} placeholder="Search automation" />
      </div>
      {resource.loading && !resource.data ? <Loading /> : !visible.length ? <Empty icon={tab === 'Attempts' ? History : Workflow} title={search ? 'No matching entries' : 'No ' + tab.toLowerCase() + ' entries yet'} description="Booking notification events will appear here." /> :
        tab === 'Queue' ? <Table headers={['Reference', 'State', 'Attempts', 'Next attempt', 'Action']}>
          {visible.map(job => <tr key={job.event_id}><td><strong>{job.booking_reference}</strong></td><td><Tag value={job.status} /></td><td>{job.attempts}</td>
            <td>{job.status === 'pending' ? displayDate(job.next_attempt_at, zone) + ' · ' + displayTime(job.next_attempt_at, zone) : '—'}</td>
            <td>{job.status === 'failed' ? <button className="text-button" disabled={retrying === job.event_id} onClick={() => retry(job.event_id)}>Retry</button> : '—'}</td></tr>)}
        </Table> : tab === 'Attempts' ? <Table headers={['Reference', 'Result', 'Attempt', 'Detail', 'Timestamp']}>
          {visible.map(item => <tr key={item.event_id + item.number}><td>{references[item.event_id] || item.event_id}</td><td><Tag value={item.status} /></td><td>{item.number}</td><td>{niceLabel(item.detail)}</td><td>{displayDate(item.timestamp, zone)} · {displayTime(item.timestamp, zone)}</td></tr>)}
        </Table> : <ul className="list divide record-list">
          {visible.map(item => <li className="list-row" key={item.notification_id}><span className="row-icon violet"><Workflow size={17} /></span>
            <div><strong>{item.title}</strong><span>{item.message}</span></div><time><Clock3 size={14} />{displayTime(item.created_at, zone)}</time>
          </li>)}
        </ul>}
    </section>
  </>
}

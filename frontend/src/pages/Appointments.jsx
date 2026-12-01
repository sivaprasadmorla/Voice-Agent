import { CalendarDays, ChevronLeft, ChevronRight, Clock3, Lock, Plus, X } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Dialog, Empty, ErrorNotice, Loading, PageHeading, SearchBox, Tag } from '../components/ui'
import { useResource } from '../hooks/useResource'
import { getAll, request } from '../services/api'
import { displayDate, displayTime, instantForDate, localDate, money } from '../utils/format'

const loadSchedule = signal => Promise.all([
  getAll('/appointments', signal), getAll('/appointments/blocks', signal), request('/services', { signal }),
])
const statuses = ['confirmed', 'cancelled', 'completed', 'no_show']
const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function utcDay(value) {
  return value.toISOString().slice(0, 10)
}

function Calendar({ month, selected, today, appointments, blocks, choose, navigate, jump }) {
  const first = new Date(month + '-01T00:00:00Z')
  const year = first.getUTCFullYear()
  const monthIndex = first.getUTCMonth()
  const start = (first.getUTCDay() + 6) % 7
  const size = new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate()
  const days = Array.from({ length: Math.ceil((size + start) / 7) * 7 }, (_, i) => new Date(Date.UTC(year, monthIndex, i + 1 - start)))
  const monthName = first.toLocaleDateString('en-IN', { month: 'long', year: 'numeric', timeZone: 'UTC' })
  return <section className="card calendar">
    <div className="card-heading"><h2>{monthName}</h2><div className="calendar-actions">
      <button className="button secondary small" onClick={jump}>Today</button>
      <button className="icon-button" aria-label="Previous month" onClick={() => navigate(-1)}><ChevronLeft size={20} /></button>
      <button className="icon-button" aria-label="Next month" onClick={() => navigate(1)}><ChevronRight size={20} /></button>
    </div></div>
    <div className="calendar-grid">
      {weekdays.map(day => <span className="weekday" key={day}>{day}</span>)}
      {days.map(day => {
        const key = utcDay(day)
        const count = appointments[key] || 0
        const block = blocks.has(key)
        return <button
          type="button" key={key} onClick={() => choose(key)}
          className={'calendar-day' + (key === selected ? ' picked' : '') + (day.getUTCMonth() !== monthIndex ? ' outside' : '')}
          aria-pressed={key === selected} aria-current={key === today ? 'date' : undefined}
          aria-label={day.toLocaleDateString('en-IN', { dateStyle: 'full', timeZone: 'UTC' }) + (count ? ', ' + count + ' bookings' : '') + (block ? ', blocked time' : '')}
        ><span>{day.getUTCDate()}</span><div className="calendar-markers">{count > 0 && <i />}{block && <i className="block-marker" />}</div></button>
      })}
    </div>
  </section>
}

export default function Appointments({ zone, onChanged }) {
  const data = useResource(loadSchedule)
  const today = localDate(undefined, zone)
  const [month, setMonth] = useState(today.slice(0, 7))
  const [day, setDay] = useState(today)
  const [allDates, setAllDates] = useState(false)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('')
  const [dialog, setDialog] = useState(null)
  const [actionError, setActionError] = useState('')
  const [appointments, blocks, services] = data.data || [[], [], []]
  const counts = appointments.reduce((counts, item) => {
    if (item.status !== 'cancelled') {
      const key = localDate(item.starts_at, zone)
      counts[key] = (counts[key] || 0) + 1
    }
    return counts
  }, {})
  const blockDates = new Set(blocks.map(item => localDate(item.starts_at, zone)))
  const visibleBlocks = blocks.filter(item => localDate(item.starts_at, zone) === day)
  const visible = appointments.filter(item => (allDates || day === localDate(item.starts_at, zone))
    && (!filter || filter === item.status)
    && [item.customer_name, item.reference, item.service_name].some(value => value.toLowerCase().includes(search.trim().toLowerCase())))

  function choose(value) { setDay(value); setMonth(value.slice(0, 7)); setAllDates(false) }
  function navigate(delta) {
    const date = new Date(month + '-01T00:00:00Z')
    date.setUTCMonth(date.getUTCMonth() + delta)
    choose(utcDay(date))
  }
  function changed() { setDialog(null); data.reload(); onChanged() }
  async function removeBlock(id) {
    setActionError('')
    try { await request('/appointments/blocks/' + id, { method: 'DELETE' }); changed() }
    catch (failure) { setActionError(failure.message) }
  }

  return <>
    <PageHeading title="Appointments" description="Review the clinic calendar and manage bookings.">
      <button className="button primary" disabled={!services.length} onClick={() => setDialog('book')}><Plus size={18} /> New appointment</button>
    </PageHeading>
    <ErrorNotice text={data.error || actionError} retry={data.error ? data.reload : undefined} />
    <div className="schedule-grid">
      <Calendar month={month} selected={day} today={today} appointments={counts} blocks={blockDates} choose={choose} navigate={navigate} jump={() => choose(today)} />
      <section className="card day-card">
        <div className="card-heading"><div><h2>{displayDate(day + 'T12:00:00Z', 'UTC')}</h2><p>{zone.replaceAll('_', ' ')}</p></div>
          <button className="button secondary small" disabled={day < today} onClick={() => setDialog('block')}><Lock size={15} /> Block time</button>
        </div>
        {visibleBlocks.length ? <ul className="list divide">
          {visibleBlocks.map(item => <li className="list-row" key={item.id}><span className="row-icon amber"><Lock size={16} /></span>
            <div><strong>{item.reason}</strong><span>{displayTime(item.starts_at, zone)} – {displayTime(item.ends_at, zone)}</span></div>
            <button className="icon-button" aria-label={'Remove block ' + item.reason} onClick={() => removeBlock(item.id)}><X size={18} /></button>
          </li>)}
        </ul> : <Empty icon={Clock3} title="No blocked time" description="Block time for a break or staff meeting." />}
      </section>
    </div>
    <section className="card record-panel appointment-table">
      <div className="record-header"><h2>{allDates ? 'All appointments' : 'Appointments for selected date'}</h2><div className="filters">
        <button className="button secondary small" aria-pressed={allDates} onClick={() => setAllDates(!allDates)}>{allDates ? 'Selected date' : 'All dates'}</button>
        <SearchBox value={search} onChange={setSearch} placeholder="Search appointments" />
        <select value={filter} onChange={event => setFilter(event.target.value)} aria-label="Appointment status">
          <option value="">All statuses</option>
          {statuses.map(value => <option value={value} key={value}>{value === 'no_show' ? 'No show' : value[0].toUpperCase() + value.slice(1)}</option>)}
        </select>
      </div></div>
      {data.loading && !data.data ? <Loading /> : visible.length ? <div className="table-scroll"><table>
        <thead><tr>{['Customer', 'Service', 'Date and time', 'Status', 'Reference'].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody>{visible.map(item => <tr key={item.reference}>
          <td><button className="table-link" onClick={() => setDialog(item)}><strong>{item.customer_name}</strong><span>Manage booking</span></button></td>
          <td>{item.service_name}</td><td>{displayDate(item.starts_at, zone)} · {displayTime(item.starts_at, zone)}</td><td><Tag value={item.status} /></td><td>{item.reference}</td>
        </tr>)}</tbody>
      </table></div> : <Empty icon={CalendarDays} title={search || filter ? 'No matching appointments' : 'No appointments here'} description="Use the calendar or create a new appointment." />}
    </section>
    {dialog === 'book' && <BookingDialog close={() => setDialog(null)} done={booking => {
      choose(localDate(booking.starts_at, zone))
      changed()
    }} zone={zone} day={day < today ? today : day} today={today} services={services} />}
    {dialog === 'block' && <BlockDialog close={() => setDialog(null)} done={changed} zone={zone} day={day} />}
    {dialog?.reference && <StatusDialog item={dialog} zone={zone} close={() => setDialog(null)} done={changed} />}
  </>
}

function BookingDialog({ close, done, day, today, services, zone }) {
  const [service, setService] = useState(services[0].id)
  const [date, setDate] = useState(day)
  const [slot, setSlot] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [offer, setOffer] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)
  const load = useCallback(signal => date ? request('/appointments/availability?' + new URLSearchParams({
    service_id: service, date,
  }), { signal }) : Promise.resolve({ slots: [] }), [service, date])
  const availability = useResource(load)

  async function submit(event) {
    event.preventDefault()
    setError('')
    setWorking(true)
    try {
      if (offer) setResult(await request('/appointments/confirm', { method: 'POST', json: { offer_id: offer.offer_id, confirm: true } }))
      else setOffer(await request('/appointments/offers', { method: 'POST', json: {
        service_id: service, starts_at: slot, customer_name: name, email: email.trim() || null,
      } }))
    } catch (failure) {
      setError(failure.message)
      if ([409, 410].includes(failure.status)) { setOffer(null); setSlot(''); availability.reload() }
    } finally { setWorking(false) }
  }

  return <Dialog title={result ? 'Appointment confirmed' : offer ? 'Review appointment' : 'New appointment'} onClose={result ? () => done(result) : close}>
    <ErrorNotice text={error} />
    {result ? <>
      <div className="notice success" role="status"><strong>Reference {result.reference}</strong></div>
      <div className="form-actions"><button className="button primary" onClick={() => done(result)}>Done</button></div>
    </> : <form className="form-stack" onSubmit={submit}>
      {offer ? <div className="review">
        <strong>{offer.service_name}</strong><span>{name}</span>
        <span>{displayDate(offer.starts_at, zone)} at {displayTime(offer.starts_at, zone)}</span>
        <span>{money(offer.price, offer.currency)}</span>
      </div> : <>
        <label>Service<select required value={service} onChange={event => { setService(event.target.value); setSlot('') }}>
          {services.map(item => <option value={item.id} key={item.id}>{item.name} · {money(item.price, item.currency)}</option>)}
        </select></label>
        <label>Clinic date<input type="date" required min={today} value={date} onChange={event => { setDate(event.target.value); setSlot('') }} /></label>
        <label>Available time<select required value={slot} disabled={availability.loading} onChange={event => setSlot(event.target.value)}>
          <option value="">{availability.loading ? 'Loading times…' : availability.data?.slots.length ? 'Choose a time' : 'No available times'}</option>
          {availability.data?.slots.map(item => <option value={item.starts_at} key={item.starts_at}>{displayTime(item.starts_at, zone)}</option>)}
        </select></label>
        <ErrorNotice text={availability.error} retry={availability.reload} />
        <label>Customer name<input required minLength={2} maxLength={80} value={name} onChange={event => setName(event.target.value)} /></label>
        <label>Email (optional)<input type="email" maxLength={254} value={email} onChange={event => setEmail(event.target.value)} /></label>
      </>}
      <div className="form-actions">
        {offer && <button className="button secondary" type="button" disabled={working} onClick={() => setOffer(null)}>Edit details</button>}
        <button className="button primary" disabled={working || (!offer && (!slot || availability.loading))}>{working ? 'Saving…' : offer ? 'Confirm appointment' : 'Review booking'}</button>
      </div>
    </form>}
  </Dialog>
}

function BlockDialog({ close, done, zone, day }) {
  const [start, setStart] = useState('12:00')
  const [end, setEnd] = useState('13:00')
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function save(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await request('/appointments/blocks', { method: 'POST', json: {
        starts_at: instantForDate(day, start, zone), ends_at: instantForDate(day, end, zone), reason,
      } })
      done()
    } catch (failure) { setError(failure.message) }
    finally { setBusy(false) }
  }
  return <Dialog title="Block clinic time" onClose={close}>
    <ErrorNotice text={error} />
    <form className="form-stack" onSubmit={save}>
      <p className="muted">{day} · {zone}</p>
      <div className="form-columns"><label>Start<input type="time" required step={900} value={start} onChange={event => setStart(event.target.value)} /></label>
        <label>End<input type="time" required step={900} value={end} onChange={event => setEnd(event.target.value)} /></label></div>
      <label>Reason<input required maxLength={120} value={reason} onChange={event => setReason(event.target.value)} /></label>
      <div className="form-actions"><button className="button primary" disabled={busy}>Block time</button></div>
    </form>
  </Dialog>
}

function StatusDialog({ item, zone, close, done }) {
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function update(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try { await request('/appointments/' + item.reference + '/status', { method: 'PATCH', json: { status } }); done() }
    catch (failure) { setError(failure.message) }
    finally { setBusy(false) }
  }
  return <Dialog title="Manage appointment" onClose={close}>
    <ErrorNotice text={error} />
    <form className="form-stack" onSubmit={update}>
      <div className="review"><strong>{item.service_name} · {item.customer_name}</strong><span>{item.reference} · {displayDate(item.starts_at, zone)} at {displayTime(item.starts_at, zone)}</span><Tag value={item.status} /></div>
      {item.status === 'confirmed' && <>
        <label>New status<select value={status} onChange={event => setStatus(event.target.value)} required>
          <option value="">Choose status</option><option value="cancelled">Cancel appointment</option><option value="completed">Mark completed</option><option value="no_show">Mark no show</option>
        </select></label>
        <div className="form-actions"><button className="button primary" disabled={!status || busy}>{status === 'cancelled' ? 'Confirm cancellation' : 'Save status'}</button></div>
      </>}
    </form>
  </Dialog>
}

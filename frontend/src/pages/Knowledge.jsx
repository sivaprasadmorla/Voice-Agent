import { BookOpen, Building2, CircleHelp, ClipboardList, Plus, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Empty, ErrorNotice, Loading, PageHeading } from '../components/ui'
import { useResource } from '../hooks/useResource'
import { request } from '../services/api'

const loadKnowledge = signal => request('/admin/knowledge', { signal })
const loadAnswers = signal => request('/admin/knowledge/answers', { signal })
const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const tabs = [
  ['business', 'Business', Building2], ['services', 'Services and pricing', ClipboardList], ['faq', 'FAQs', CircleHelp],
  ['answers', 'Call answers', BookOpen],
]
const terms = value => value.split(/[\n,]/).map(item => item.trim()).filter(Boolean)

export default function Knowledge({ onSave }) {
  const knowledge = useResource(loadKnowledge)
  return <>
    <PageHeading title="Business knowledge" description="Manage the information the receptionist uses in replies." />
    <ErrorNotice text={knowledge.error} retry={knowledge.reload} />
    {knowledge.loading && !knowledge.data && <Loading />}
    {knowledge.data && <Editor initial={knowledge.data} onSave={onSave} />}
  </>
}

function Editor({ initial, onSave }) {
  const [tab, setTab] = useState('business')
  const [data, setData] = useState(initial)
  const [drafts, setDrafts] = useState({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')

  function prepare(section, value) {
    if (section === 'services') return value.map(item => ({ ...item, aliasesText: item.aliases.join(', '), key: item.id }))
    if (section === 'faq') return value.map((item, index) => ({ ...item, phrasesText: item.phrases.join(', '), key: index }))
    return value
  }

  const value = drafts[tab] ?? prepare(tab, data[tab])
  function edit(next) {
    setDrafts(drafts => ({ ...drafts, [tab]: next }))
    setSaved('')
    setError('')
  }

  async function save(event) {
    event.preventDefault()
    setError('')
    setSaved('')
    setSaving(true)
    let json = value
    if (tab === 'services') json = { services: value.map(item => ({
      id: item.id, name: item.name, aliases: terms(item.aliasesText),
      price: Number(item.price), duration_minutes: Number(item.duration_minutes),
    })) }
    if (tab === 'faq') json = { faq: value.map(item => ({ phrases: terms(item.phrasesText), answer: item.answer })) }
    try {
      const updated = await request('/admin/knowledge/' + tab, { method: 'PUT', json })
      setData(updated)
      setDrafts(prior => ({ ...prior, [tab]: undefined }))
      setSaved('Changes saved and applied.')
      onSave()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSaving(false)
    }
  }

  return <section className="card knowledge-panel">
    <nav className="knowledge-tabs" aria-label="Knowledge sections">{tabs.map(([key, label, Icon]) =>
      <button key={key} disabled={saving} type="button" onClick={() => { setTab(key); setSaved(''); setError('') }} aria-pressed={tab === key}>
        <Icon size={17} />{label}
      </button>)}</nav>
    {tab === 'answers' ? <CallAnswers onSave={onSave} /> : <form className="knowledge-form form-stack" onSubmit={save}>
      <ErrorNotice text={error} />
      {saved && <div className="notice success" role="status">{saved}</div>}
      <fieldset disabled={saving} className="form-stack">
        {tab === 'business' && <BusinessForm value={value} onChange={edit} />}
        {tab === 'services' && <ServicesForm value={value} onChange={edit} currency={data.business.currency} />}
        {tab === 'faq' && <FaqForm value={value} onChange={edit} />}
      </fieldset>
      <div className="form-actions"><button className="button primary" disabled={saving || drafts[tab] === undefined}><Save size={17} />{saving ? 'Saving…' : 'Save changes'}</button></div>
    </form>}
  </section>
}

function CallAnswers({ onSave }) {
  const stored = useResource(loadAnswers)
  const [draft, setDraft] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const answers = draft ?? stored.data?.answers ?? []

  function edit(next) {
    setDraft(next)
    setSaved('')
    setError('')
  }

  async function save(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setSaved('')
    try {
      await request('/admin/knowledge/answers', { method: 'PUT', json: { answers } })
      stored.reload()
      setDraft(null)
      setSaved('Answers saved and indexed.')
      onSave()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSaving(false)
    }
  }

  return <form className="knowledge-form form-stack" onSubmit={save}>
    <p>Add public information the receptionist can share with any caller. Enter one question and its approved answer in the same language.</p>
    <ErrorNotice text={stored.error || error} retry={stored.error ? stored.reload : undefined} />
    {saved && <div className="notice success" role="status">{saved}</div>}
    {!stored.data && stored.loading && <Loading />}
    {stored.data && <fieldset disabled={saving || stored.loading} className="form-stack">
      {answers.map((item, i) => {
        const set = field => event => edit(answers.map((row, index) => index === i ? { ...row, [field]: event.target.value } : row))
        return <article className="editor-row" key={i}>
          <div className="card-heading"><h2>{item.question || 'New answer'}</h2>
            <button type="button" className="icon-button" aria-label={'Remove answer ' + (i + 1)}
              onClick={() => edit(answers.filter((_, index) => index !== i))}><Trash2 size={17} /></button></div>
          <label>Language<select value={item.language} onChange={set('language')}>
            <option value="en">English</option><option value="te">Telugu</option>
          </select></label>
          <label>Question<input required minLength={3} maxLength={300} value={item.question} onChange={set('question')} /></label>
          <label>Spoken answer<textarea required minLength={3} maxLength={600} rows={3} value={item.answer} onChange={set('answer')} /></label>
          {item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer">Official source</a>}
        </article>
      })}
      <button type="button" className="button secondary align-start" disabled={answers.length >= 300} onClick={() => {
        edit([...answers, { language: 'en', question: '', answer: '' }])
      }}><Plus size={17} /> Add call answer</button>
      <div className="form-actions"><button className="button primary" disabled={draft === null}><Save size={17} />{saving ? 'Indexing…' : 'Save and index answers'}</button></div>
    </fieldset>}
  </form>
}

function BusinessForm({ value, onChange }) {
  const update = field => event => onChange({ ...value, [field]: event.target.value })
  return <>
    <div className="form-columns">
      <label>Business name<input required maxLength={120} value={value.name} onChange={update('name')} /></label>
      <label>Timezone<input required value={value.timezone} onChange={update('timezone')} placeholder="Asia/Kolkata" /></label>
      <label>Currency code<input required maxLength={3} pattern="[A-Z]{3}" value={value.currency} onChange={update('currency')} /></label>
      <label>Spoken currency<input required value={value.price_unit} onChange={update('price_unit')} /></label>
      {!value.public_information_only && <>
        <label>Opens at<input required type="time" value={value.opens_at.slice(0, 5)} onChange={update('opens_at')} /></label>
        <label>Closes at<input required type="time" value={value.closes_at.slice(0, 5)} onChange={update('closes_at')} /></label>
      </>}
    </div>
    {!value.public_information_only && <fieldset className="days-field"><legend>Working days</legend><div className="day-pills">
      {days.map(day => <label key={day}><input type="checkbox" checked={value.working_days.includes(day)} onChange={() => {
        const selected = new Set(value.working_days)
        if (selected.has(day)) selected.delete(day)
        else selected.add(day)
        onChange({ ...value, working_days: days.filter(item => selected.has(item)) })
      }} /><span>{day.slice(0, 3)}</span></label>)}
    </div></fieldset>}
    <label>Escalation team<input required value={value.team} onChange={update('team')} /></label>
    <label>Contact instructions<textarea rows={2} value={value.contact_instructions} onChange={update('contact_instructions')} /></label>
    <label>Emergency response<textarea required rows={2} value={value.emergency_response} onChange={update('emergency_response')} /></label>
  </>
}

function ServicesForm({ value, onChange, currency }) {
  return <>
    {value.map((item, index) => {
      const set = field => event => onChange(value.map((row, i) => i === index ? { ...row, [field]: event.target.value } : row))
      return <article className="editor-row" key={item.key}>
        <div className="card-heading"><h2>{item.name || 'New service'}</h2>
          <button className="icon-button" type="button" aria-label={'Remove ' + (item.name || 'new service')} disabled={value.length <= 1}
            onClick={() => onChange(value.filter((_, i) => i !== index))}><Trash2 size={17} /></button></div>
        <div className="form-columns"><label>Service name<input required maxLength={80} value={item.name} onChange={set('name')} /></label>
          <label>Service ID<input required pattern={'[a-z0-9_\\-]+'} maxLength={80} readOnly={!item.new} value={item.id} onChange={set('id')} /></label>
          <label>Price ({currency})<input required type="number" min={0} step={1} value={item.price} onChange={set('price')} /></label>
          <label>Duration (minutes)<input required type="number" min={1} max={1440} step={1} value={item.duration_minutes} onChange={set('duration_minutes')} /></label>
        </div>
        <label>Aliases (comma separated)<input value={item.aliasesText} onChange={set('aliasesText')} /></label>
      </article>
    })}
    <button className="button secondary align-start" type="button" onClick={() => onChange([...value, {
      key: crypto.randomUUID(), id: '', name: '', aliasesText: '', price: 0, duration_minutes: 30, new: true,
    }])}><Plus size={17} /> Add service</button>
  </>
}

function FaqForm({ value, onChange }) {
  return <>
    {!value.length && <Empty icon={CircleHelp} title="No FAQ entries" description="Add a question and the reply VoiceDesk should give." />}
    {value.map((item, index) => {
      const set = field => event => onChange(value.map((row, i) => i === index ? { ...row, [field]: event.target.value } : row))
      return <article className="editor-row" key={item.key}>
        <div className="card-heading"><h2>{terms(item.phrasesText)[0] || 'New FAQ'}</h2>
          <button className="icon-button" type="button" aria-label={'Remove FAQ ' + (index + 1)} onClick={() => onChange(value.filter((_, i) => i !== index))}><Trash2 size={17} /></button></div>
        <label>Matching phrases (comma separated)<input required value={item.phrasesText} onChange={set('phrasesText')} /></label>
        <label>Answer<textarea required rows={3} value={item.answer} onChange={set('answer')} /></label>
      </article>
    })}
    <button className="button secondary align-start" type="button" onClick={() => onChange([...value, {
      key: crypto.randomUUID(), phrasesText: '', answer: '',
    }])}><Plus size={17} /> Add FAQ</button>
  </>
}

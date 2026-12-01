import { AlertCircle, CalendarDays, Search, X } from 'lucide-react'
import { useEffect, useId, useRef } from 'react'
import { niceLabel } from '../utils/format'

export const WAVE = [7, 10, 13, 9, 21, 15, 29, 19, 40, 28, 54, 37, 68, 48, 84, 60, 97, 72, 48, 65, 34, 49, 22, 35, 14, 26, 12, 17, 9, 11, 5]

export function Waveform({ level = 0, animated = false }) {
  return <div className={'waveform' + (animated ? ' wave-active' : '')} aria-hidden="true">
    {WAVE.map((height, i) => <span key={i} style={{
      '--height': height + '%', '--phase': (i * -51) + 'ms', '--amplitude': Math.min(1.4, Math.max(.65, .8 + level * 3)),
    }} />)}
  </div>
}

export function PageHeading({ title, description, children }) {
  return <div className="page-heading">
    <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    {children && <div className="page-actions">{children}</div>}
  </div>
}

export function Empty({ icon: Icon = CalendarDays, title, description }) {
  return <div className="empty">
    <span className="empty-icon"><Icon size={20} strokeWidth={1.7} /></span>
    <strong>{title}</strong>
    {description && <span>{description}</span>}
  </div>
}

export function ErrorNotice({ text, retry }) {
  if (!text) return null
  return <div className="notice error" role="alert">
    <AlertCircle size={18} /><span>{text}</span>{retry && <button className="text-button" onClick={retry}>Retry</button>}
  </div>
}

export function Loading({ label = 'Loading…' }) {
  return <div className="loading" role="status"><span className="spinner" />{label}</div>
}

export function Tag({ value, label }) {
  return <span className={'tag tag-' + value}>{label || niceLabel(value)}</span>
}

export function SearchBox({ value, onChange, placeholder }) {
  return <label className="search-box">
    <Search size={17} aria-hidden="true" />
    <input aria-label={placeholder} placeholder={placeholder} value={value} onChange={event => onChange(event.target.value)} />
  </label>
}

export function Dialog({ title, onClose, children }) {
  const dialog = useRef(null)
  const titleId = useId()
  useEffect(() => {
    const panel = dialog.current
    panel.showModal()
    return () => panel.close()
  }, [])
  return <dialog ref={dialog} className="dialog" aria-labelledby={titleId} onCancel={event => {
    event.preventDefault()
    onClose()
  }} onClick={event => { if (event.target === dialog.current) onClose() }}>
    <div className="dialog-inner">
      <div className="card-heading"><h2 id={titleId}>{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={onClose}><X size={19} /></button></div>
      {children}
    </div>
  </dialog>
}

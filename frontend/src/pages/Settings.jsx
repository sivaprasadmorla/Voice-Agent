import { AudioLines, Database, Moon, Phone, Shield, SlidersHorizontal, Sun, Workflow } from 'lucide-react'
import { ErrorNotice, PageHeading, Tag } from '../components/ui'

export default function Settings({ health, overview, dark, setDark, muted, setMuted }) {
  const runtime = health.data
  const callLanguages = (runtime?.phone_languages || ['en']).map(code => code === 'te' ? 'Telugu' : 'English').join(' and ')
  const systems = [
    [AudioLines, 'Whisper', 'Local speech recognition', runtime?.whisper_files_present, 'Models present', 'Model needed'],
    [AudioLines, 'Piper', 'Local speech synthesis', runtime?.piper_files_present, 'Models present', 'Model needed'],
    [Shield, 'Claude', 'Optional intent classification', runtime?.claude_configured, 'Configured', 'Local rules'],
    [Workflow, 'n8n', 'Booking notifications', runtime?.n8n_configured, 'Configured', 'Delivery paused'],
    [Database, 'Transcript storage', 'Stored locally for conversation review', overview.data?.transcripts_enabled, 'Text enabled', 'Metrics only'],
  ]
  return <>
    <PageHeading title="Settings" description="Check phone setup and manage your display and audio preferences." />
    <ErrorNotice text={health.error || overview.error} retry={health.error ? health.reload : overview.reload} />
    <div className="settings-grid">
      <section className="card settings-card phone-settings">
        <div className="card-heading"><h2><Phone size={17} /> Incoming calls</h2>
          <Tag value={runtime?.phone_configured ? 'resolved' : 'idle'} label={runtime ? (runtime.phone_configured ? 'Webhook configured' : 'Setup required') : 'Unknown'} />
        </div>
        <div className="settings-row"><div><strong>Call languages</strong><span>{callLanguages}{runtime?.phone_language_selection === 'auto' && runtime?.phone_languages?.length > 1 ? ' · Automatic detection' : ''}. Connect your Twilio number to <code>/twilio/calls/incoming</code>.</span></div></div>
        <div className="settings-row"><div><strong>English phone voice</strong><span>Set <code>VOICEDESK_PHONE_VOICE_SAMPLE</code> in <code>.env</code> to use a local voice recording.</span></div>
          <Tag value={runtime?.phone_voice_configured ? 'resolved' : 'idle'} label={runtime ? (runtime.phone_voice_configured ? 'Local clone configured' : 'Standard voice') : 'Unknown'} />
        </div>
      </section>
      <section className="card settings-card">
        <div className="card-heading"><h2><SlidersHorizontal size={17} /> Preferences</h2></div>
        <div className="settings-row"><div><strong>Appearance</strong><span>Applies to this browser.</span></div>
          <div className="segments">
            <button aria-pressed={!dark} className={!dark ? 'selected' : ''} onClick={() => setDark(false)}><Sun size={15} /> Light</button>
            <button aria-pressed={dark} className={dark ? 'selected' : ''} onClick={() => setDark(true)}><Moon size={15} /> Dark</button>
          </div>
        </div>
        <div className="settings-row"><div><strong>Play spoken replies</strong><span>Read replies aloud during browser tests when Piper is available.</span></div>
          <button className="switch" role="switch" aria-label="Play spoken replies" aria-checked={!muted} onClick={() => setMuted(!muted)}><span /></button>
        </div>
      </section>
      <section className="card settings-card">
        <div className="card-heading"><h2>Service status</h2><button className="text-button" onClick={() => { health.reload(); overview.reload() }}>Refresh</button></div>
        {systems.map(([Icon, title, description, ready, ok, off]) => <div className="settings-row" key={title}>
          <Icon size={17} /><div><strong>{title}</strong><span>{description}</span></div>
          <Tag value={ready ? 'resolved' : 'idle'} label={ready == null ? 'Unknown' : ready ? ok : off} />
        </div>)}
      </section>
    </div>
  </>
}

import { AudioLines, Mic, Plus, Send, Square, Upload, Volume2, VolumeX } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Empty, ErrorNotice, PageHeading, Waveform } from '../components/ui'
import { request } from '../services/api'
import { openRecorder } from '../services/recording'
import { openSpeechContext, playSpeechStream } from '../services/speech'
import { assistantStrings } from './assistantStrings'

const teluguPrompts = ['హాస్పిటల్ ఎక్కడ ఉంది?', 'సండే ఎమర్జెన్సీ ఓపెన్ ఉంటుందా?', 'అపాయింట్‌మెంట్ ఎలా బుక్ చేయాలి?']

export default function Assistant({ active, health, muted, setMuted, onTurn }) {
  const [status, setStatus] = useState('idle')
  const [level, setLevel] = useState(0)
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState([])
  const [error, setError] = useState('')
  const [canReplay, setCanReplay] = useState(false)
  const [selectedLanguage, setSelectedLanguage] = useState('')
  const session = useRef(null)
  const generation = useRef(0)
  const recorder = useRef(null)
  const timeout = useRef(null)
  const network = useRef(null)
  const player = useRef(null)
  const lastUrl = useRef(null)
  const lastMessage = useRef(null)
  const fileInput = useRef(null)
  const mutedRef = useRef(muted)
  mutedRef.current = muted
  const busy = ['permission', 'listening', 'processing'].includes(status)
  const runtime = health.data
  const mode = selectedLanguage || (runtime?.browser_auto_language ? 'auto' : runtime?.language || 'en')
  const automatic = mode === 'auto'
  const language = automatic ? (messages.at(-1)?.language || runtime?.language || 'en') : mode
  const models = runtime?.browser_languages?.[language] || runtime
  const prompts = automatic ? [assistantStrings.prompts[0], teluguPrompts[0], teluguPrompts[1]]
    : language === 'te' ? teluguPrompts : assistantStrings.prompts
  const requestedLanguage = selectedLanguage || (automatic ? 'auto' : '')
  const languageQuery = requestedLanguage ? '?language=' + requestedLanguage : ''
  const strings = assistantStrings

  function stopPlayback() {
    if (player.current) {
      player.current.onended = null
      player.current.onerror = null
      player.current.pause()
      player.current = null
    }
  }

  function cancelWork() {
    generation.current++
    clearTimeout(timeout.current)
    recorder.current?.cancel()
    recorder.current = null
    network.current?.abort()
    stopPlayback()
  }

  useEffect(() => {
    if (!active) {
      cancelWork()
      setStatus('idle')
      setLevel(0)
    }
  }, [active])

  useEffect(() => () => {
    cancelWork()
    if (lastUrl.current) URL.revokeObjectURL(lastUrl.current)
  }, [])

  useEffect(() => { if (active && messages.length) lastMessage.current?.scrollIntoView({ block: 'nearest' }) }, [messages, active])

  async function play(url) {
    stopPlayback()
    const audio = new Audio(url)
    player.current = audio
    audio.onended = () => {
      if (player.current === audio) setStatus('idle')
    }
    audio.onerror = () => {
      if (player.current === audio) {
        setStatus('idle')
        setError(strings.audioError)
      }
    }
    setStatus('speaking')
    try { await audio.play() } catch {
      if (player.current === audio) setStatus('idle')
    }
  }

  async function send(input) {
    const isVoice = input instanceof Blob
    network.current?.abort()
    stopPlayback()
    const current = ++generation.current
    setError('')
    setStatus('processing')
    const controller = new AbortController()
    network.current = controller
    const context = mutedRef.current ? null : openSpeechContext()
    try {
      if (!session.current) {
        const result = await request('/sessions' + languageQuery, { method: 'POST', signal: controller.signal })
        if (current !== generation.current) return
        session.current = result.session_id
      }
      const common = { method: 'POST', session: session.current, signal: controller.signal }
      const turn = isVoice
        ? await request('/voice?speak=false' + (requestedLanguage ? '&language=' + requestedLanguage : ''), { ...common, body: input })
        : await request('/chat' + languageQuery, { ...common, json: { text: input, speak: false } })
      if (current !== generation.current) return
      setMessages(items => [...items, turn])
      if (!isVoice) setQuestion(prior => prior.trim() === input ? '' : prior)
      onTurn()
      const voice = runtime?.browser_languages?.[turn.language] || models
      if (mutedRef.current || !voice?.piper_files_present) {
        if (!mutedRef.current && turn.language === 'te') setError(strings.teluguVoiceUnavailable)
        setStatus('idle')
        return
      }
      setStatus('preparingAudio')
      const audio = await request('/reply-audio?language=' + encodeURIComponent(turn.language) + '&stream=' + (context?.state === 'running'), {
        ...common, audio: true, json: { text: turn.message },
      })
      if (current !== generation.current) return
      const streamed = context && audio.headers.has('X-Audio-Sample-Rate')
      const blob = streamed ? await playSpeechStream(audio, context, {
        signal: controller.signal,
        onStart: () => { if (current === generation.current) setStatus('speaking') },
      }) : await audio.blob()
      if (current !== generation.current) return
      if (lastUrl.current) URL.revokeObjectURL(lastUrl.current)
      lastUrl.current = URL.createObjectURL(blob)
      setCanReplay(true)
      if (streamed || mutedRef.current) setStatus('idle')
      else await play(lastUrl.current)
    } catch (failure) {
      if (current !== generation.current || controller.signal.aborted) return
      const expired = failure.code === 'session_not_found'
      setError(expired ? strings.expired : failure.message || strings.requestFailed)
      setStatus('idle')
    } finally {
      context?.close().catch(() => {})
    }
  }

  async function finishRecording() {
    const recording = recorder.current
    if (!recording) return
    recorder.current = null
    clearTimeout(timeout.current)
    const current = generation.current
    setStatus('processing')
    setLevel(0)
    try {
      const wave = await recording.stop()
      if (current === generation.current) await send(wave)
    } catch (failure) {
      recording.cancel()
      if (current === generation.current) {
        setStatus('idle')
        setError(failure.message || strings.readFailed)
      }
    }
  }

  async function startRecording() {
    network.current?.abort()
    stopPlayback()
    const current = ++generation.current
    setError('')
    setStatus('permission')
    try {
      const capture = await openRecorder(value => {
        if (current === generation.current) setLevel(value)
      }, () => {
        if (current === generation.current) finishRecording()
      })
      if (current !== generation.current) {
        capture.cancel()
        return
      }
      recorder.current = capture
      setStatus('listening')
      timeout.current = setTimeout(finishRecording, 29200)
    } catch (failure) {
      if (current !== generation.current) return
      setStatus('idle')
      setError(failure.name === 'NotAllowedError'
        ? strings.micDenied
        : failure.message || strings.micFailed)
    }
  }

  function reset() {
    cancelWork()
    session.current = null
    if (lastUrl.current) URL.revokeObjectURL(lastUrl.current)
    lastUrl.current = null
    setCanReplay(false)
    setQuestion('')
    setMessages([])
    setStatus('idle')
    setLevel(0)
    setError('')
  }

  function handleMicrophone() {
    if (status === 'listening') finishRecording()
    else if (status === 'speaking') { cancelWork(); setStatus('idle') }
    else startRecording()
  }

  const controlLabel = status === 'listening' ? strings.stop : status === 'speaking' ? strings.stopAudio : strings.record
  const muteLabel = muted ? strings.unmute : strings.mute
  return <div>
    <PageHeading title={strings.title} description={runtime?.reply_style === 'tenglish' ? 'Ask in English or Telugu. Replies are spoken in Tenglish.' : strings.subtitle}>
      {Object.keys(runtime?.browser_languages || {}).length > 1 && <div className="segments" role="group" aria-label="Speech language">
        {(runtime.browser_auto_language ? ['auto', 'en', 'te'] : ['en', 'te']).map(code => <button key={code} type="button"
          className={code === mode ? 'selected' : ''} aria-pressed={code === mode} onClick={() => {
            if (code === mode) return
            reset()
            setSelectedLanguage(code)
          }}>{code === 'auto' ? 'Auto' : code === 'te' ? 'Telugu' : 'English'}</button>)}
      </div>}
      <button className="button secondary" onClick={reset}><Plus size={17} /> {strings.newSession}</button>
    </PageHeading>
    <div className="assistant-grid">
      <section className="assistant-stage panel-dark">
        <div className="stage-top"><AudioLines size={21} /><span>VoiceDesk AI</span></div>
        <Waveform level={level} animated={status === 'listening' || status === 'speaking'} />
        <div className="stage-status" role="status"><span className={'status-dot ' + status} />{strings.states[status]}</div>
        <p>{status === 'listening' ? strings.listening : strings.instruction}</p>
        <div className="stage-controls">
          <button className="round-button side-control" aria-label={muteLabel} title={muteLabel} aria-pressed={muted} onClick={() => {
            if (!muted && (status === 'speaking' || status === 'preparingAudio')) { cancelWork(); setStatus('idle') }
            setMuted(!muted)
          }}>{muted ? <VolumeX size={20} /> : <Volume2 size={20} />}</button>
          <button className="round-button microphone" aria-label={controlLabel} title={controlLabel}
            onClick={handleMicrophone} disabled={status === 'permission' || status === 'processing' || models?.whisper_files_present === false}>
            {status === 'listening' || status === 'speaking' ? <Square size={22} /> : <Mic size={25} />}
          </button>
          <button className="round-button side-control" aria-label={strings.upload} title={strings.upload}
            disabled={busy || models?.whisper_files_present === false} onClick={() => fileInput.current?.click()}><Upload size={19} /></button>
          <input ref={fileInput} type="file" hidden accept=".wav,audio/wav,audio/x-wav" onChange={event => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (!file) return
            if (file.size > 6 * 1024 * 1024) { setError(strings.wavLarge); return }
            send(new Blob([file], { type: 'audio/wav' }))
          }} />
        </div>
        {canReplay && <button className="text-button replay" disabled={status !== 'idle'} onClick={() => play(lastUrl.current)}>{strings.replay}</button>}
        <small>{strings.disclosure}</small>
      </section>
      <section className="card transcript">
        <div className="card-heading"><div><h2>{strings.conversation}</h2><p>{strings.history}</p></div></div>
        <div className="transcript-scroll" aria-live="polite">
          {!messages.length && <Empty icon={AudioLines} title={strings.begin} description={strings.beginDetail} />}
          {messages.map((item, i) => <div className="turn" key={i}>
            <div className="bubble user"><span>{strings.you}</span><p lang={/[\u0c00-\u0c7f]/u.test(item.transcript) ? 'te' : 'en'}>{item.transcript}</p></div>
            <div className="bubble assistant"><span>VoiceDesk AI</span><p lang={item.language || language}>{item.message}</p></div>
          </div>)}
          <div ref={lastMessage} />
        </div>
        <div className="transcript-footer">
          <ErrorNotice text={error} />
          {!messages.length && <div className="prompts">{prompts.map(text => <button key={text} lang={teluguPrompts.includes(text) ? 'te' : 'en'} disabled={busy} onClick={() => send(text)}>{text}</button>)}</div>}
          <form className="composer" onSubmit={event => { event.preventDefault(); if (!busy && question.trim()) send(question.trim()) }}>
            <input aria-label={strings.message} placeholder={strings.placeholder} maxLength={1000} value={question} onChange={event => setQuestion(event.target.value)} />
            <button className="button primary" type="submit" aria-label={strings.send} disabled={busy || !question.trim()}><Send size={18} /></button>
          </form>
        </div>
      </section>
    </div>
  </div>
}

import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'

const health = {
  status: 'ok', business: 'BrightSmile Dental Clinic', whisper_files_present: true, piper_files_present: true,
  claude_configured: false, n8n_configured: false,
}
const service = { id: 'dental-cleaning', name: 'Dental cleaning', price: 1500, currency: 'INR', duration_minutes: 45 }
const slot = { starts_at: '2090-03-06T09:00:00+05:30', ends_at: '2090-03-06T09:45:00+05:30' }
const overview = {
  business_name: health.business, timezone: 'Asia/Kolkata', upcoming: [], activity: [],
  metrics: {
    total_conversations: 3, confirmed_appointments: 0, pending_enquiries: 1, unresolved_conversations: 0,
    measured_turns: 4, average_response_ms: 175, average_transcription_ms: null, average_synthesis_ms: null,
  },
}
const shared = {
  '/health': health,
  '/admin/overview': overview,
  '/appointments': [],
  '/appointments/blocks': [],
  '/services': [service],
}

function setPage(page) {
  window.history.replaceState({}, '', page ? '#' + page : '#overview')
}

function mockApi(routes = {}) {
  const calls = []
  vi.stubGlobal('fetch', async (address, options = {}) => {
    const url = new URL(address, 'http://localhost')
    const path = url.pathname.replace(/^\/api/, '')
    const body = typeof options.body === 'string' ? JSON.parse(options.body) : options.body
    const call = { path, body, search: url.searchParams, headers: options.headers, method: options.method }
    calls.push(call)
    const route = Object.hasOwn(routes, path) ? routes[path] : shared[path]
    if (route === undefined) return new Response(null, { status: 404 })
    const result = typeof route === 'function' ? await route(call) : route
    return result instanceof Response ? result : Response.json(result)
  })
  return calls
}

beforeEach(() => {
  setPage('')
  localStorage.clear()
  HTMLElement.prototype.scrollIntoView = vi.fn()
  window.scrollTo = vi.fn()
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})

afterEach(() => cleanup())

describe('VoiceDesk web flows', () => {
  it('renders real API figures and preserves theme preferences', async () => {
    mockApi()
    render(<App />)
    expect(await screen.findByText('175 ms')).toBeTruthy()
    const figures = screen.getByRole('region', { name: 'Key figures' })
    expect(within(figures).getByText('3')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark mode' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('voicedesk-theme')).toBe('dark')
  })

  it('uses one session for text and WAV and renders completed turns', async () => {
    setPage('assistant')
    localStorage.setItem('voicedesk-muted', '1')
    const calls = mockApi({
      '/sessions': { session_id: 'synthetic-session' },
      '/chat': { transcript: 'Hello VoiceDesk', message: 'Welcome to BrightSmile.', source: 'rules' },
      '/voice': { transcript: 'Are you open Sunday?', message: 'We are closed on Sunday.', source: 'rules' },
    })
    const { container } = render(<App />)
    await screen.findByText('Local instance')
    expect(screen.getByText('You are interacting with an AI receptionist.')).toBeTruthy()
    fireEvent.change(screen.getByRole('textbox', { name: 'Message' }), { target: { value: 'Hello VoiceDesk' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Welcome to BrightSmile.')).toBeTruthy()
    const file = new File(['sample'], 'test.wav', { type: 'audio/wav' })
    fireEvent.change(container.querySelector('input[type="file"]'), { target: { files: [file] } })
    expect(await screen.findByText('We are closed on Sunday.')).toBeTruthy()
    const sent = calls.filter(call => ['/chat', '/voice'].includes(call.path))
    expect(sent.map(call => call.headers['X-Session-ID'])).toEqual(['synthetic-session', 'synthetic-session'])
    expect(sent[0].body).toEqual({ text: 'Hello VoiceDesk', speak: false })
    expect(sent[1].headers['Content-Type']).toBe('audio/wav')
    expect(sent[1].search.get('speak')).toBe('false')
    expect(calls.filter(call => call.path === '/sessions')).toHaveLength(1)
  })

  it('shows the reply and accepts a new question while speech is still rendering', async () => {
    setPage('assistant')
    let finishAudio
    const speech = new Promise(resolve => { finishAudio = resolve })
    const calls = mockApi({
      '/sessions': { session_id: 'synthetic-session' },
      '/chat': call => ({ transcript: call.body.text, message: 'Answer to ' + call.body.text, language: 'en' }),
      '/reply-audio': () => speech,
    })
    render(<App />)
    await screen.findByText('Local instance')
    const input = screen.getByRole('textbox', { name: 'Message' })
    fireEvent.change(input, { target: { value: 'Location' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Answer to Location')).toBeTruthy()
    expect(await screen.findByText('Preparing audio')).toBeTruthy()
    fireEvent.change(input, { target: { value: 'Phone number' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Answer to Phone number')).toBeTruthy()
    expect(calls.filter(call => call.path === '/chat')).toHaveLength(2)
    finishAudio(new Response(null, { status: 503 }))
  })

  it('keeps staff controls in English when the browser test voice is set to Telugu', async () => {
    setPage('assistant')
    localStorage.setItem('voicedesk-muted', '1')
    const question = 'హాస్పిటల్ ఎక్కడ ఉంది?'
    const answer = 'ఆదివారం క్లినిక్ మూసి ఉంటుంది.'
    const calls = mockApi({
      '/health': { ...health, browser_languages: { en: health, te: health } },
      '/sessions': { session_id: 'telugu-smoke-session' },
      '/chat': { transcript: question, message: answer, source: 'rules' },
    })
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Test receptionist' })).toBeTruthy()
    fireEvent.click(await screen.findByRole('button', { name: 'Telugu' }))
    fireEvent.click(screen.getByRole('button', { name: question }))
    expect((await screen.findByText(answer)).getAttribute('lang')).toBe('te')
    expect(calls.find(call => call.path === '/chat').body.text).toBe(question)
    expect(calls.find(call => call.path === '/sessions').search.get('language')).toBe('te')
    expect(calls.find(call => call.path === '/chat').search.get('language')).toBe('te')
  })

  it('keeps one automatic session and marks replies in their detected language', async () => {
    setPage('assistant')
    localStorage.setItem('voicedesk-muted', '1')
    const teluguQuestion = 'హాస్పిటల్ ఎక్కడ ఉంది?'
    const teluguReply = 'ఆదివారం క్లినిక్ మూసి ఉంటుంది.'
    const calls = mockApi({
      '/health': { ...health, browser_auto_language: true, browser_languages: { en: health, te: health } },
      '/sessions': { session_id: 'automatic-session' },
      '/chat': call => call.body.text === teluguQuestion
        ? { transcript: teluguQuestion, message: teluguReply, language: 'te' }
        : { transcript: call.body.text, message: 'The clinic is closed on Sunday.', language: 'en' },
    })
    render(<App />)
    expect((await screen.findByRole('button', { name: 'Auto' })).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(screen.getByRole('button', { name: teluguQuestion }))
    expect((await screen.findByText(teluguReply)).getAttribute('lang')).toBe('te')
    fireEvent.change(screen.getByRole('textbox', { name: 'Message' }), { target: { value: 'Are you open Sunday?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect((await screen.findByText('The clinic is closed on Sunday.')).getAttribute('lang')).toBe('en')
    expect(calls.filter(call => call.path === '/sessions')).toHaveLength(1)
    expect(calls.filter(call => call.path === '/chat').map(call => call.search.get('language'))).toEqual(['auto', 'auto'])
  })

  it('requires a reviewed offer before confirming an appointment', async () => {
    setPage('appointments')
    const calls = mockApi({
      '/appointments/availability': { timezone: 'Asia/Kolkata', slots: [slot] },
      '/appointments/offers': { ...slot, offer_id: 'offer-1', service_name: service.name, price: service.price, currency: 'INR' },
      '/appointments/confirm': { ...slot, reference: 'VD-0123456789AB', status: 'confirmed' },
    })
    render(<App />)
    const open = await screen.findByRole('button', { name: 'New appointment' })
    await waitFor(() => expect(open.disabled).toBe(false))
    fireEvent.click(open)
    const dialog = screen.getByRole('dialog')
    await within(dialog).findByRole('option', { name: /9:00/i })
    fireEvent.change(within(dialog).getByLabelText('Available time'), { target: { value: slot.starts_at } })
    fireEvent.change(within(dialog).getByLabelText('Customer name'), { target: { value: 'Synthetic Sample' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Review booking' }))
    const confirm = await within(dialog).findByRole('button', { name: 'Confirm appointment' })
    expect(calls.some(call => call.path === '/appointments/confirm')).toBe(false)
    fireEvent.click(confirm)
    expect(await within(dialog).findByText('Reference VD-0123456789AB')).toBeTruthy()
    expect(calls.find(call => call.path === '/appointments/confirm').body).toEqual({ offer_id: 'offer-1', confirm: true })
  })

  it('loads, filters, and opens conversation history', async () => {
    setPage('conversations')
    const one = { id: 'a', excerpt: 'How much is cleaning?', updated_at: slot.starts_at, last_topic: 'services', last_mode: 'text', resolution: 'resolved', turn_count: 1 }
    mockApi({
      '/admin/conversations': [one, { ...one, id: 'b', excerpt: 'I need a human', resolution: 'pending', last_topic: 'escalation' }],
      '/admin/conversations/a': { ...one, turns: [{ created_at: slot.starts_at, elapsed_ms: 35, mode: 'text', intent: 'services', transcript: one.excerpt, response: 'The price is ₹1,500.' }] },
    })
    render(<App />)
    await screen.findByText(one.excerpt)
    fireEvent.change(screen.getByRole('textbox', { name: 'Search conversations' }), { target: { value: 'cleaning' } })
    expect(screen.queryByText('I need a human')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /How much is cleaning/ }))
    expect(await screen.findByText('The price is ₹1,500.')).toBeTruthy()
  })

  it('saves a service price through the knowledge API', async () => {
    setPage('knowledge')
    const payload = {
      business: {
        name: health.business, timezone: 'Asia/Kolkata', currency: 'INR', price_unit: 'rupees', working_days: ['Monday'],
        opens_at: '09:00:00', closes_at: '17:00:00', team: 'clinic staff', emergency_response: 'Contact emergency services.', contact_instructions: '',
      },
      services: [{ ...service, aliases: ['cleaning'] }], faq: [],
    }
    const calls = mockApi({
      '/admin/knowledge': payload,
      '/admin/knowledge/services': call => ({ ...payload, services: call.body.services }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Services and pricing' }))
    fireEvent.change(screen.getByLabelText('Price (INR)'), { target: { value: '1600' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Changes saved and applied.')).toBeTruthy()
    expect(calls.find(call => call.path === '/admin/knowledge/services').body.services[0].price).toBe(1600)
  })
})

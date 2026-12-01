const base = import.meta.env.DEV ? '/api' : ''

export class ApiError extends Error {
  constructor(message, status, code) {
    super(message)
    this.status = status
    this.code = code
  }
}

export async function request(path, { method = 'GET', json, body, session, signal, audio = false } = {}) {
  const headers = { Accept: audio ? 'audio/wav, application/octet-stream' : 'application/json' }
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(json)
  } else if (body instanceof Blob) {
    headers['Content-Type'] = body.type
  }
  if (session) headers['X-Session-ID'] = session
  const response = await fetch(base + path, { method, headers, body, signal })
  if (response.status === 204) return null
  if (audio && response.ok) return response
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = Array.isArray(data?.detail)
      ? data.detail.map(item => item.msg.replace(/^Value error, /, '')).join(' ')
      : data?.detail
    throw new ApiError(data?.error?.message || detail || 'VoiceDesk could not complete the request.', response.status, data?.error?.code)
  }
  if (!data) throw new ApiError('The app could not reach the VoiceDesk API.', response.status)
  return data
}

export async function getAll(path, signal) {
  const rows = []
  for (let offset = 0; ; offset += 100) {
    const query = (path.includes('?') ? '&' : '?') + 'limit=100&offset=' + offset
    const batch = await request(path + query, { signal })
    rows.push(...batch)
    if (batch.length < 100) return rows
  }
}

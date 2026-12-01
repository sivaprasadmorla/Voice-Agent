import { wavFile } from './recording'

const MAX_REPLY_SECONDS = 38

export function openSpeechContext() {
  if (!window.AudioContext) return null
  try {
    const context = new AudioContext()
    context.resume().catch(() => {})
    return context
  } catch {
    return null
  }
}

export async function playSpeechStream(response, context, { signal, onStart }) {
  const rate = Number(response.headers.get('X-Audio-Sample-Rate'))
  if (rate !== 44100 || !response.body) throw new Error('The audio stream is unavailable.')
  const reader = response.body.getReader()
  const frames = []
  const batchBytes = Math.floor(rate * 0.18) * 4
  let pending = new Uint8Array()
  let nextAt = 0
  let length = 0
  let finished
  let stop
  const interrupted = new Promise(resolve => { stop = resolve })
  signal.addEventListener('abort', stop, { once: true })
  try {
    signal.throwIfAborted()
    while (true) {
      const { value, done } = await reader.read()
      if (done && !pending.length) break
      const data = new Uint8Array(pending.length + (value?.length || 0))
      data.set(pending)
      if (value) data.set(value, pending.length)
      if (!done && data.length < batchBytes) {
        pending = data
        continue
      }
      const size = data.length - data.length % 4
      pending = data.slice(size)
      if (done && pending.length) throw new Error('The audio stream ended mid-sample.')
      if (!size) continue

      const samples = new Float32Array(data.buffer, 0, size / 4)
      length += samples.length
      if (length > rate * MAX_REPLY_SECONDS) throw new Error('The audio reply exceeded 38 seconds.')
      frames.push(samples)
      const buffer = context.createBuffer(1, samples.length, rate)
      buffer.copyToChannel(samples, 0)
      const source = context.createBufferSource()
      source.buffer = buffer
      source.connect(context.destination)
      nextAt = Math.max(nextAt, context.currentTime + 0.025)
      finished = new Promise(resolve => { source.onended = resolve })
      source.start(nextAt)
      nextAt += buffer.duration
      if (frames.length === 1) onStart()
    }
    if (!frames.length) throw new Error('The voice server returned no audio.')
    await Promise.race([finished, interrupted])
    signal.throwIfAborted()
    return wavFile(frames, rate)
  } finally {
    signal.removeEventListener('abort', stop)
    await reader.cancel().catch(() => {})
  }
}

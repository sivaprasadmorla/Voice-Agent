const MAX_SECONDS = 29.5
const END_SILENCE_MS = 900
const MIN_SPEECH_MS = 150

export function createSpeechEndDetector() {
  let noise = 0.003
  let voicedMs = 0
  let quietMs = 0
  let heardSpeech = false
  let ended = false
  return (level, durationMs) => {
    if (ended || !durationMs) return false
    const threshold = heardSpeech ? Math.max(0.008, noise * 2) : Math.max(0.012, noise * 3)
    if (level >= threshold) {
      quietMs = 0
      voicedMs += durationMs
      if (voicedMs >= MIN_SPEECH_MS) heardSpeech = true
    } else if (heardSpeech) {
      quietMs += durationMs
    } else {
      voicedMs = 0
      noise = noise * 0.9 + level * 0.1
    }
    ended = heardSpeech && quietMs >= END_SILENCE_MS
    return ended
  }
}

export function wavFile(chunks, sampleRate) {
  const frameCount = chunks.reduce((total, chunk) => total + chunk.length, 0)
  const rate = Math.min(sampleRate, 48000)
  const frames = Math.min(Math.floor(frameCount * rate / sampleRate), Math.floor(rate * MAX_SECONDS))
  const bytes = new ArrayBuffer(44 + frames * 2)
  const view = new DataView(bytes)
  const write = (offset, text) => Array.from(text).forEach((letter, index) => view.setUint8(offset + index, letter.charCodeAt()))
  write(0, 'RIFF')
  view.setUint32(4, bytes.byteLength - 8, true)
  write(8, 'WAVE')
  write(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  write(36, 'data')
  view.setUint32(40, frames * 2, true)
  let chunkIndex = 0
  let offset = 0
  for (let i = 0; i < frames; i++) {
    const source = Math.floor(i * sampleRate / rate)
    while (source - offset >= chunks[chunkIndex].length) offset += chunks[chunkIndex++].length
    const value = Math.max(-1, Math.min(1, chunks[chunkIndex][source - offset]))
    view.setInt16(44 + i * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true)
  }
  return new Blob([bytes], { type: 'audio/wav' })
}

export async function openRecorder(onLevel, onSpeechEnd) {
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
    throw new Error('Microphone recording requires a supported browser on localhost or HTTPS.')
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 }, video: false })
  let context
  try {
    try { context = new AudioContext({ sampleRate: 16000 }) } catch { context = new AudioContext() }
    await context.audioWorklet.addModule(import.meta.env.BASE_URL + 'pcm-recorder.js')
    await context.resume()
    const source = context.createMediaStreamSource(stream)
    const worklet = new AudioWorkletNode(context, 'voicedesk-pcm', { channelCount: 1, channelCountMode: 'explicit' })
    const silent = context.createGain()
    silent.gain.value = 0
    source.connect(worklet).connect(silent).connect(context.destination)
    const chunks = []
    const speechEnded = onSpeechEnd ? createSpeechEndDetector() : null
    let finishFlush
    let closed = false
    worklet.port.onmessage = ({ data }) => {
      if (data.type === 'flushed') {
        finishFlush?.()
      } else {
        chunks.push(data.samples)
        const power = data.samples.reduce((sum, value) => sum + value * value, 0)
        const level = Math.sqrt(power / data.samples.length)
        onLevel(level)
        if (!finishFlush && speechEnded?.(level, data.samples.length / context.sampleRate * 1000)) onSpeechEnd()
      }
    }
    function close() {
      if (closed) return
      closed = true
      stream.getTracks().forEach(track => track.stop())
      source.disconnect()
      worklet.port.close()
      worklet.disconnect()
      silent.disconnect()
      context.close().catch(() => {})
    }
    return {
      cancel: close,
      async stop() {
        await new Promise(resolve => {
          const fallback = setTimeout(resolve, 300)
          finishFlush = () => {
            clearTimeout(fallback)
            resolve()
          }
          worklet.port.postMessage('flush')
        })
        close()
        return wavFile(chunks, context.sampleRate)
      },
    }
  } catch (error) {
    stream.getTracks().forEach(track => track.stop())
    context?.close().catch(() => {})
    throw error
  }
}

export function speechUrl(base64) {
  const binary = atob(base64)
  const bytes = Uint8Array.from(binary, letter => letter.charCodeAt(0))
  return URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' }))
}

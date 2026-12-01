import { describe, expect, it, vi } from 'vitest'
import { createSpeechEndDetector, openRecorder } from './recording'

describe('PCM microphone recording', () => {
  it('waits for a full pause after speech and triggers once', () => {
    const heard = createSpeechEndDetector()
    for (let frame = 0; frame < 16; frame++) expect(heard(0.004, 100)).toBe(false)
    expect(heard(0.07, 100)).toBe(false)
    expect(heard(0.01, 100)).toBe(false)
    for (let frame = 0; frame < 9; frame++) expect(heard(0.004, 100)).toBe(false)
    expect(heard(0.06, 200)).toBe(false)
    for (let frame = 0; frame < 7; frame++) expect(heard(0.004, 100)).toBe(false)
    expect(heard(0.03, 100)).toBe(false)
    for (let frame = 0; frame < 8; frame++) expect(heard(0.004, 100)).toBe(false)
    expect(heard(0.004, 100)).toBe(true)
    expect(heard(0.004, 100)).toBe(false)
  })

  it('flushes a mono 16 kHz WAV and releases the microphone', async () => {
    const stopTrack = vi.fn()
    const closed = vi.fn(async () => {})
    const addModule = vi.fn(async () => {})
    Object.defineProperty(window.navigator, 'mediaDevices', {
      configurable: true, value: { getUserMedia: async () => ({ getTracks: () => [{ stop: stopTrack }] }) },
    })
    const node = () => ({ connect: next => next, disconnect: () => {} })
    vi.stubGlobal('AudioContext', class {
      sampleRate = 16000
      audioWorklet = { addModule }
      destination = {}
      resume = async () => {}
      close = closed
      createGain = () => ({ ...node(), gain: { value: 1 } })
      createMediaStreamSource = node
    })
    vi.stubGlobal('AudioWorkletNode', class {
      connect = next => next
      disconnect = () => {}
      port = {
        close() {},
        postMessage: () => {
          this.port.onmessage({ data: { type: 'audio', samples: new Float32Array([.5, -.5, .25]) } })
          this.port.onmessage({ data: { type: 'flushed' } })
        },
      }
    })
    const meter = vi.fn()
    const recorder = await openRecorder(meter)
    const blob = await recorder.stop()
    const bytes = await new Promise(resolve => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result)
      reader.readAsArrayBuffer(blob)
    })
    const wav = new DataView(bytes)
    expect(blob.type).toBe('audio/wav')
    expect(wav.getUint32(0)).toBe(0x52494646)
    expect(wav.getUint16(22, true)).toBe(1)
    expect(wav.getUint32(24, true)).toBe(16000)
    expect(wav.getUint16(34, true)).toBe(16)
    expect(wav.getInt16(46, true)).toBe(-16384)
    expect(addModule).toHaveBeenCalledWith('/app/pcm-recorder.js')
    expect(meter).toHaveBeenCalledOnce()
    expect(stopTrack).toHaveBeenCalledOnce()
    expect(closed).toHaveBeenCalledOnce()
  })
})

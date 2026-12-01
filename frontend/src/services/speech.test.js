import { expect, it, vi } from 'vitest'
import { playSpeechStream } from './speech'

it('plays PCM split across network packets and saves a replay', async () => {
  const raw = new Uint8Array(new Float32Array([0.5, -0.25]).buffer)
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(raw.slice(0, 3))
      controller.enqueue(raw.slice(3))
      controller.close()
    },
  })
  const response = new Response(body, { headers: { 'X-Audio-Sample-Rate': '44100' } })
  const copyToChannel = vi.fn()
  const play = vi.fn()
  const context = {
    currentTime: 1,
    destination: {},
    createBuffer: () => ({ duration: 2 / 44100, copyToChannel }),
    createBufferSource: () => ({
      connect() {},
      start(time) { play(time); this.onended() },
    }),
  }
  const onStart = vi.fn()
  const blob = await playSpeechStream(response, context, { signal: new AbortController().signal, onStart })
  expect(copyToChannel).toHaveBeenCalledWith(new Float32Array([0.5, -0.25]), 0)
  expect(play).toHaveBeenCalledOnce()
  expect(onStart).toHaveBeenCalledOnce()
  expect(blob.type).toBe('audio/wav')
})

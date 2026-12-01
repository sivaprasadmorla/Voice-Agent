class PCMRecorder extends AudioWorkletProcessor {
  buffer = new Float32Array(2048)
  used = 0

  constructor() {
    super()
    this.port.onmessage = event => {
      if (event.data === 'flush') {
        this.flush()
        this.port.postMessage({ type: 'flushed' })
      }
    }
  }

  flush() {
    if (!this.used) return
    const samples = this.buffer.slice(0, this.used)
    this.port.postMessage({ type: 'audio', samples }, [samples.buffer])
    this.used = 0
  }

  process(inputs) {
    const source = inputs[0]?.[0]
    if (source) {
      for (const value of source) {
        this.buffer[this.used++] = value
        if (this.used === this.buffer.length) this.flush()
      }
    }
    return true
  }
}

registerProcessor('voicedesk-pcm', PCMRecorder)

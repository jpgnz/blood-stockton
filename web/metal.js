// The sound host for metal.wasm. This one file is both halves: the page imports
// `startMetal`, and the AudioWorklet loads it to get the processor.
// See metal/README.md for the protocol.
const PARAMS = ['distance', 'occlusion', 'dark', 'engines', 'horde', 'master', 'river', 'surf', 'gulls', 'wind']

// Resolves to a connected AudioWorkletNode once the sound is ready to play.
export async function startMetal(audio, { seed = 1, destination = audio.destination } = {}) {
  const [bytes] = await Promise.all([
    fetch(new URL('metal.wasm', import.meta.url)).then((r) => {
      if (!r.ok) throw new Error(`metal.wasm: ${r.status}`)
      return r.arrayBuffer()
    }),
    audio.audioWorklet.addModule(import.meta.url),
  ])
  const node = new AudioWorkletNode(audio, 'metal', {
    numberOfInputs: 0,
    outputChannelCount: [2],
    processorOptions: { module: bytes, seed },
  })
  const ready = new Promise((resolve, reject) => {
    node.port.addEventListener('message', ({ data }) => {
      if (data.type === 'ready') resolve()
      if (data.type === 'error') reject(new Error(data.message))
    })
    // A suspended context never runs the processor; do not hold the page for it.
    setTimeout(resolve, 3000)
  })
  node.port.start()
  node.connect(destination)
  audio.resume().catch(() => {})
  await ready
  return node
}

const Base = globalThis.AudioWorkletProcessor ?? class {}

class Metal extends Base {
  constructor(options) {
    super()
    const { module, seed = 1 } = options.processorOptions ?? {}
    this.values = { distance: 1, occlusion: 0, dark: 0, engines: 0, horde: 0, master: 1, river: 0, surf: 0, gulls: 0, wind: 0.3 }
    this.ready = false
    this.blocks = 0
    this.port.onmessage = ({ data }) => this.message(data)
    if (module) this.start(module, seed)
  }

  // `source` is a WebAssembly.Module or the bytes of one.
  start(source, seed) {
    try {
      const module = source instanceof WebAssembly.Module ? source : new WebAssembly.Module(source)
      const e = new WebAssembly.Instance(module, {}).exports
      e.__wasm_call_ctors?.()
      const size = e.met_size() >>> 0
      const state = e.blood_alloc(size, 16) >>> 0
      const buffers = e.blood_alloc(1024, 16) >>> 0
      if (!state || !buffers) throw new Error('metal: out of memory')
      new Uint8Array(e.memory.buffer, state, size).fill(0)
      e.met_init(state, seed >>> 0)
      this.e = e
      this.state = state
      this.lp = buffers
      this.rp = buffers + 512
      this.left = new Float32Array(e.memory.buffer, this.lp, 128)
      this.right = new Float32Array(e.memory.buffer, this.rp, 128)
      this.send()
    } catch (error) {
      this.port.postMessage({ type: 'error', message: String(error) })
    }
  }

  send() {
    this.e.met_params(this.state, ...PARAMS.map((name) => this.values[name]))
  }

  message(m) {
    if (m.type === 'wasm') return this.start(m.module, m.seed ?? 1)
    if (m.type === 'params') {
      for (const name of PARAMS) if (name in m) this.values[name] = m[name]
      if (this.e) this.send()
    } else if (!this.e) {
      return
    } else if (m.type === 'seek') {
      // For testing: jump to a bar counted from the drop.
      this.e.met_seek(this.state, m.bar >>> 0)
    } else if (m.type === 'drop') {
      this.e.met_drop(this.state)
    } else if (m.type === 'hit') {
      this.e.met_hit(this.state, m.kind >>> 0, m.intensity ?? 1, m.pan ?? 0)
    }
  }

  process(inputs, outputs) {
    const e = this.e
    if (!e) return true
    if (!this.ready) {
      // A couple of slices of the sample bank per block; each is well under 1 ms.
      if (e.met_prepare(this.state) >= 1 || e.met_prepare(this.state) >= 1) {
        this.ready = true
        this.port.postMessage({ type: 'ready' })
      }
      return true
    }
    const out = outputs[0]
    const frames = out[0].length
    for (let at = 0; at < frames; at += 128) {
      const n = Math.min(128, frames - at)
      e.met_render(this.state, this.lp, n, this.rp, n)
      out[0].set(n === 128 ? this.left : this.left.subarray(0, n), at)
      out[1]?.set(n === 128 ? this.right : this.right.subarray(0, n), at)
    }
    // Every sixth block is 62.5 times a second.
    if (++this.blocks >= 6) {
      this.blocks = 0
      this.port.postMessage({ type: 'beat', beat: e.met_beat(this.state), level: e.met_level(this.state), time: currentTime })
    }
    return true
  }
}

globalThis.registerProcessor?.('metal', Metal)

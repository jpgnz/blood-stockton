// The browser side of a Blood program: it starts the wasm module and forwards graphics, files, sound and
// input. Everything that decides what happens or what is drawn lives in Blood (see ../game).
const canvas = document.getElementById('view')
const bar = document.getElementById('bar')
const pauseButton = document.getElementById('pause')
const scenes = document.getElementById('scenes')
const homeButton = document.getElementById('home')
const resetButton = document.getElementById('reset')
const query = new URLSearchParams(location.search)
const utf8 = new TextDecoder()
const fail = (message) => {
  document.body.classList.add('failed')
  document.getElementById('error').textContent = message
  throw new Error(message)
}

const adapter = await navigator.gpu?.requestAdapter({ powerPreference: 'high-performance' })
if (!adapter) fail('This needs WebGPU. Try a recent Chrome, Edge or Safari on a computer with a graphics card.')
const device = await adapter.requestDevice()
device.addEventListener('uncapturederror', (e) => console.error(e.error.message))
device.lost.then((info) => info.reason !== 'destroyed' && fail('The graphics device was lost. Reload to try again.'))
const context = canvas.getContext('webgpu')
const canvasFormat = navigator.gpu.getPreferredCanvasFormat()
context.configure({ device, format: canvasFormat, alphaMode: 'opaque' })

let wasm, game, ground, encoder, pass
const objects = [null]
const pending = new Set()
const bytes = (ptr, length) => new Uint8Array(wasm.memory.buffer, ptr >>> 0, length)
const text = (ptr, length) => utf8.decode(bytes(ptr, length))
const keep = (object) => objects.push(object) - 1
const write = (stride) => (buffer, offset, ptr, count) =>
  count && device.queue.writeBuffer(objects[buffer], offset, wasm.memory.buffer, ptr >>> 0, count * stride)

// Descriptors are WebGPU's own, as JSON. "#12" is object 12, "#0" is the screen, "@screen" its format.
const resolve = (value) => {
  if (Array.isArray(value)) return value.map(resolve)
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, resolve(v)]))
  if (value === '@screen') return canvasFormat
  if (value === '#0') return context.getCurrentTexture().createView()
  return typeof value === 'string' && value[0] === '#' ? objects[value.slice(1)] : value
}
const create = {
  1: (d) => device.createBuffer(d),
  2: (d) => device.createTexture(d),
  3: (d) => d.texture.createView(d.view),
  4: (d) => device.createSampler(d),
  5: (d) => device.createBindGroupLayout(d),
  6: (d) => device.createPipelineLayout(d),
  7: (d) => device.createBindGroup(d),
  8: (d) => device.createRenderPipeline(d),
}
const RENDER_PASS = 9

const track = (promise) => {
  pending.add(promise)
  promise.catch((e) => fail('Could not load the ride: ' + e.message)).finally(() => pending.delete(promise))
}
const get = async (url) => {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${url} (${response.status})`)
  return response
}
const makeMips = mipmapper()

const env = {
  host_create(kind, ptr, length) {
    const json = JSON.parse(text(ptr, length))
    return keep(kind === RENDER_PASS ? json : create[kind](resolve(json)))
  },
  host_shader(ptr, length) {
    return keep(device.createShaderModule({ code: text(ptr, length) }))
  },
  host_destroy(id) {
    objects[id]?.destroy?.()
    objects[id] = null
  },
  host_write_f32: write(4),
  host_write_u32: write(4),
  host_write_vertices: write(32),
  host_write_zombies: write(32),
  host_write_particles: write(32),
  host_write_trucks: write(64),
  host_write_heights(texture, width, height, ptr, count) {
    device.queue.writeTexture({ texture: objects[texture] }, bytes(ptr, count * 2), { bytesPerRow: width * 2 }, [width, height])
  },
  host_mips(texture) {
    makeMips(objects[texture], 0)
  },
  host_mips_layer(texture, layer) {
    makeMips(objects[texture], layer)
  },
  host_image(id, texture, x, y, ptr, length) {
    const url = text(ptr, length)
    track((async () => {
      const image = await createImageBitmap(await (await get(url)).blob(), { colorSpaceConversion: 'none' })
      device.queue.copyExternalImageToTexture({ source: image }, { texture: objects[texture], origin: [x, y] }, [image.width, image.height])
      image.close()
      wasm.gm_image(game, id)
    })())
  },
  host_image_layer(id, texture, layer, ptr, length) {
    const url = text(ptr, length)
    track((async () => {
      const image = await createImageBitmap(await (await get(url)).blob(), { colorSpaceConversion: 'none' })
      device.queue.copyExternalImageToTexture({ source: image }, { texture: objects[texture], origin: [0, 0, layer] }, [image.width, image.height])
      image.close()
      wasm.gm_image(game, id)
    })())
  },
  host_file(id, ptr, length) {
    const url = text(ptr, length)
    track((async () => {
      const stream = (await get(url)).body.pipeThrough(new DecompressionStream('gzip'))
      const data = new Uint8Array(await new Response(stream).arrayBuffer())
      const at = wasm.blood_alloc(data.length, 16) >>> 0
      bytes(at, data.length).set(data)
      wasm.gm_file(game, id, at, data.length / 2, ground, GROUND)
      wasm.blood_free(at, data.length)
    })())
  },
  host_pass(id) {
    pass = encoder.beginRenderPass(resolve(objects[id]))
  },
  host_end: () => pass.end(),
  host_pipeline: (id) => pass.setPipeline(objects[id]),
  host_bind: (group, id) => pass.setBindGroup(group, objects[id]),
  host_vertices: (slot, id) => pass.setVertexBuffer(slot, objects[id]),
  host_indices: (id) => pass.setIndexBuffer(objects[id], 'uint32'),
  host_draw: (vertices, instances, first) => pass.draw(vertices, instances, 0, first),
  host_draw_indexed: (count, instances, firstIndex, baseVertex, firstInstance) =>
    pass.drawIndexed(count, instances, firstIndex, baseVertex, firstInstance),
  host_sound: (distance, occlusion, dark, engines, horde, master, river, surf, gulls, wind) => {
    levels = { distance, occlusion, dark, engines, horde, master, river, surf, gulls, wind }
    sound?.port.postMessage({ type: 'params', ...levels })
  },
  host_offer_home: (on) => document.body.classList.toggle('knock-off', on !== 0),
  host_offer_reset: (on) => document.body.classList.toggle('taken', on !== 0),
  host_progress(scene, done) {
    const dashes = [...scenes.children]
    if (dashes[scene].ariaCurrent !== 'step') dashes.forEach((dash, i) => {
      dash.ariaCurrent = i === scene ? 'step' : null
      dash.style.setProperty('--done', i < scene ? 1 : 0)
    })
    dashes[scene].style.setProperty('--done', done)
  },
  host_drop: () => jump({ type: 'drop' }),
  host_hit: (kind, intensity, pan) => sound?.port.postMessage({ type: 'hit', kind, intensity, pan }),
}

function mipmapper() {
  const module = device.createShaderModule({
    code: `@group(0) @binding(0) var t: texture_2d<f32>; @group(0) @binding(1) var s: sampler;
      struct V { @builtin(position) p: vec4f, @location(0) uv: vec2f }
      @vertex fn v(@builtin(vertex_index) i: u32) -> V { let q = vec2f(f32(i & 1) * 4 - 1, f32(i >> 1) * 4 - 1); return V(vec4f(q, 0, 1), vec2f(q.x, -q.y) * 0.5 + 0.5); }
      @fragment fn f(i: V) -> @location(0) vec4f { return textureSample(t, s, i.uv); }`,
  })
  const sampler = device.createSampler({ minFilter: 'linear' })
  const pipelines = {}
  return (texture, layer = 0) => {
    const { format } = texture
    const pipeline = (pipelines[format] ??= device.createRenderPipeline({
      layout: 'auto', vertex: { module }, fragment: { module, targets: [{ format }] },
    }))
    const commands = device.createCommandEncoder()
    for (let level = 1; level < texture.mipLevelCount; level++) {
      const view = (baseMipLevel) => texture.createView({ dimension: '2d', baseMipLevel, mipLevelCount: 1, baseArrayLayer: layer, arrayLayerCount: 1 })
      const p = commands.beginRenderPass({ colorAttachments: [{ view: view(level), loadOp: 'clear', storeOp: 'store' }] })
      p.setPipeline(pipeline)
      p.setBindGroup(0, device.createBindGroup({
        layout: pipeline.getBindGroupLayout(0),
        entries: [{ binding: 0, resource: view(level - 1) }, { binding: 1, resource: sampler }],
      }))
      p.draw(3)
      p.end()
    }
    device.queue.submit([commands.finish()])
  }
}

let sound, song, levels
// How often the music has been told to jump. It sends the number back, because beats from before a jump are out of date.
let jumps = 0
const jump = (message) => sound?.port.postMessage({ ...message, jump: ++jumps })
function hear({ data }) {
  if (!paused && data.type === 'beat' && data.jump === jumps) wasm.gm_music(game, data.beat, data.level)
}
async function startSound() {
  try {
    const audio = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' })
    const { startMetal } = await import('./metal.js')
    sound = await startMetal(audio, { song })
    jumps = 0
    sound.port.addEventListener('message', hear)
    sound.port.start()
  } catch (e) {
    console.error('No sound:', e)
  }
}

const GROUND = 2048 * 2048
const module = await WebAssembly.compileStreaming(fetch('game.wasm'))
wasm = (await WebAssembly.instantiate(module, { env })).exports
wasm.__wasm_call_ctors?.()
const size = wasm.gm_size() >>> 0
game = wasm.blood_alloc(size, 16) >>> 0
ground = wasm.blood_alloc(GROUND * 4, 16) >>> 0
bytes(game, size).fill(0)
bytes(ground, GROUND * 4).fill(0)

const scale = Number(query.get('scale')) || Math.min(devicePixelRatio, 1.5)
const fit = () => {
  canvas.width = Math.max(1, Math.min(4096, Math.round(innerWidth * scale)))
  canvas.height = Math.max(1, Math.min(4096, Math.round(innerHeight * scale)))
}
const commands = (work) => {
  encoder = device.createCommandEncoder()
  work()
  device.queue.submit([encoder.finish()])
}
track(import('./metal.js').then(async ({ loadSong }) => (song = await loadSong('data/nuclear-riff.flac'))))
fit()
commands(() => wasm.gm_start(game, canvas.width, canvas.height))
addEventListener('resize', () => {
  fit()
  wasm.gm_resize(game, canvas.width, canvas.height)
  if (paused) draw(0)
})

const input = (kind, x = 0, y = 0) => wasm.gm_input(game, kind, x, y)
const INPUT = { drag: 1, zoom: 2, down: 3, up: 4, grab: 5, reset: 6 }
canvas.addEventListener('pointerdown', (e) => {
  if (paused) return
  canvas.setPointerCapture(e.pointerId)
  input(INPUT.grab)
})
canvas.addEventListener('pointermove', (e) => !paused && e.buttons && input(INPUT.drag, e.movementX / innerHeight, e.movementY / innerHeight))
canvas.addEventListener('wheel', (e) => !paused && input(INPUT.zoom, Math.sign(e.deltaY)), { passive: true })
const keys = { KeyW: 0, ArrowUp: 0, KeyS: 1, ArrowDown: 1, KeyA: 2, ArrowLeft: 2, KeyD: 3, ArrowRight: 3, KeyE: 4, KeyQ: 5, ShiftLeft: 6 }
addEventListener('keydown', (e) => !paused && e.code in keys && !e.repeat && input(INPUT.down, keys[e.code]))
addEventListener('keydown', (e) => !paused && e.code === 'Escape' && input(INPUT.reset))
addEventListener('keydown', (e) => {
  if (bar.inert || document.body.classList.contains('dark') || e.repeat) return
  if (e.code === 'KeyP' || (e.code === 'Space' && e.target !== homeButton && e.target !== resetButton)) {
    e.preventDefault()
    setPaused(!paused)
  }
})
resetButton.addEventListener('click', () => !paused && input(INPUT.reset))
addEventListener('keyup', (e) => e.code in keys && input(INPUT.up, keys[e.code]))
addEventListener('blur', () => Object.values(keys).forEach((key) => input(INPUT.up, key)))

const loading = document.getElementById('go')
const from = Number(query.get('t'))
let last = performance.now()
let frames = 0
let cpu = 0
let paused = false
let raf = 0
const draw = (dt) => commands(() => wasm.gm_frame(game, ground, GROUND, dt))
const frame = (now) => {
  raf = 0
  const dt = query.has('hold') || paused ? 0 : Math.min(0.1, (now - last) / 1000)
  last = now
  frames++
  const start = performance.now()
  draw(dt)
  cpu += (performance.now() - start - cpu) * 0.05
  if (!paused) raf = requestAnimationFrame(frame)
}
function setPaused(on) {
  if (paused === on) return
  paused = on
  document.body.classList.toggle('paused', paused)
  pauseButton.ariaLabel = paused ? 'Resume' : 'Pause'
  pauseButton.ariaPressed = String(paused)
  if (paused) {
    Object.values(keys).forEach((key) => input(INPUT.up, key))
    sound?.context.suspend().catch(() => {})
    if (raf) {
      cancelAnimationFrame(raf)
      raf = 0
    }
  } else {
    sound?.context.resume().catch(() => {})
    last = performance.now()
    if (!raf) raf = requestAnimationFrame(frame)
  }
}
pauseButton.addEventListener('click', () => setPaused(!paused))
while (pending.size) await Promise.all(pending)
loading.disabled = false
loading.textContent = from ? `Jump in at ${Math.floor(from / 60)}:${String(Math.floor(from % 60)).padStart(2, '0')}` : 'Head for Stockton'
document.body.classList.add('ready')
loading.addEventListener('click', async () => {
  loading.disabled = true
  document.body.classList.add('riding')
  // The page never scrolls, so a phone keeps its address bar unless asked. It has to be asked during a tap.
  if (matchMedia('(pointer: coarse)').matches) document.documentElement.requestFullscreen?.({ navigationUI: 'hide' }).catch(() => {})
  await startSound()
  wasm.gm_ride(game)
  if (from) skip(from)
  bar.inert = false
})
scenes.addEventListener('click', ({ target }) => {
  if (target === scenes) return
  wasm.gm_go(game, ground, GROUND, [...scenes.children].indexOf(target))
  follow(0)
  if (paused) draw(0)
})
homeButton.addEventListener('click', async () => {
  document.body.classList.add('dark')
  bar.inert = true
  await new Promise((resolve) => setTimeout(resolve, 900))
  sound?.context.close()
  sound = null
  wasm.gm_reset(game, ground, GROUND)
  paused = false
  pauseButton.ariaLabel = 'Pause'
  pauseButton.ariaPressed = 'false'
  document.body.classList.remove('riding', 'knock-off', 'taken', 'dark', 'paused')
  last = performance.now()
  if (!raf) raf = requestAnimationFrame(frame)
  loading.disabled = false
  loading.focus()
})

// ?t=SECONDS starts the ride that far in, music and all. With &hold it shows that moment, frozen, without
// waiting for the button. Both are for testing.
function skip(seconds) {
  wasm.gm_seek(game, ground, GROUND, seconds)
  follow(seconds)
}
// Takes the music to where the picture has jumped: `seconds` into the ride, or a whole bar after the drop.
function follow(seconds) {
  const beat = wasm.gm_beat(game)
  jump(beat < 0 ? { type: 'cue', seconds } : { type: 'seek', bar: Math.ceil(beat / 4) })
}
if (from && query.has('hold')) {
  document.body.classList.add('riding')
  skip(from)
  bar.inert = false
}
raf = requestAnimationFrame(frame)
globalThis.ride = { seek: (seconds) => wasm.gm_seek(game, ground, GROUND, seconds), draw: (dt) => draw(dt), frames: () => frames, cpu: () => cpu, levels: () => levels, beat: () => wasm.gm_beat(game), eye: () => [0, 1, 2].map((i) => wasm.gm_camera(game, i)), sound: () => sound?.context.state, paused: () => paused, device, ready: true }

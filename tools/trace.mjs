// Flies the ride without a browser and reports where the camera jerks.
// node tools/trace.mjs [FROM TO] prints every frame in that range of seconds; otherwise only a summary.
import fs from 'node:fs'
import zlib from 'node:zlib'

const [from = 1e9, to = 1e9] = process.argv.slice(2).map(Number)
const web = new URL('../web/', import.meta.url)
let next = 1
const drops = []
let now = 0
const env = new Proxy({}, { get: (_, name) => name === 'host_drop' ? () => drops.push(now) : () => (name === 'host_create' || name === 'host_shader' ? next++ : undefined) })
const wasm = (await WebAssembly.instantiate(fs.readFileSync(new URL('game.wasm', web)), { env })).instance.exports
wasm.__wasm_call_ctors?.()
const SIDE = 2048 * 2048
const block = (size) => {
  const at = wasm.blood_alloc(size, 16) >>> 0
  new Uint8Array(wasm.memory.buffer, at, size).fill(0)
  return at
}
const game = block(wasm.gm_size() >>> 0)
const ground = block(SIDE * 4)
wasm.gm_start(game, 1920, 1080)
const heights = zlib.gunzipSync(fs.readFileSync(new URL('data/mine.h16.gz', web)))
const raw = block(heights.length)
new Uint8Array(wasm.memory.buffer, raw, heights.length).set(heights)
wasm.gm_file(game, 1, raw, heights.length / 2, ground, SIDE)
wasm.gm_ride(game)

const dt = 1 / 60
const cam = () => Array.from({ length: 6 }, (_, i) => wasm.gm_camera(game, i))
const sub = (a, b) => a.map((v, i) => v - b[i])
const len = (a) => Math.hypot(...a)
let last, speed, spin
const events = []
const LENGTH = 280
for (let frame = 0; frame < LENGTH * 60; frame++) {
  now = frame * dt
  wasm.gm_frame(game, ground, SIDE, dt)
  const c = cam()
  const eye = c.slice(0, 3)
  const dir = c.slice(3)
  if (last) {
    const v = sub(eye, last.eye).map((x) => x / dt)
    const w = sub(dir, last.dir).map((x) => x / dt)
    const cut = len(v) > 1500 || len(w) > 20
    // Changes of speed (m/s) and turn rate (rad/s) within one frame are what the eye reads as a jump.
    const push = speed && !cut ? len(sub(v, speed)) : 0
    const twist = spin && !cut ? len(sub(w, spin)) : 0
    if (now >= from && now <= to) console.log(now.toFixed(2), 'speed', len(v).toFixed(1), 'push', push.toFixed(2), 'turn', len(w).toFixed(3), 'twist', twist.toFixed(3), cut ? 'CUT' : '')
    events.push({ now, push, twist, cut })
    speed = cut ? null : v
    spin = cut ? null : w
  }
  last = { eye, dir }
}
console.log('crossed the ridge at', drops.map((t) => t.toFixed(1)).join(), 's; cuts after it:', events.filter((e) => e.cut).length)
for (let t = 0; t < LENGTH; t += 10) {
  const part = events.filter((e) => e.now >= t && e.now < t + 10)
  const worst = (key) => part.reduce((a, b) => (b[key] > a[key] ? b : a))
  const p = worst('push')
  const w = worst('twist')
  console.log(`${String(t).padStart(3)} s  worst push ${p.push.toFixed(1)} m/s at ${p.now.toFixed(2)}  worst twist ${w.twist.toFixed(2)} rad/s at ${w.now.toFixed(2)}`)
}

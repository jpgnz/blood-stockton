// Serves a folder and screenshots a page in headless Chromium with WebGPU.
// node tools/shot.mjs ROOT PAGE OUT.png [--wait MS] [--size WxH] [--eval JS] [--until JS]
// Uses software rendering. For the real GPU, start tools/gpu-display.sh once and set SHOT_DISPLAY=wayland-2.
// --until polls an expression until it is truthy; --eval runs just before the shot and prints its result.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'

const [root, page, out, ...rest] = process.argv.slice(2)
const opt = (name, fallback) => {
  const i = rest.indexOf('--' + name)
  return i < 0 ? fallback : rest[i + 1]
}
const [width, height] = opt('size', '1280x720').split('x').map(Number)
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

const types = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.wasm': 'application/wasm', '.json': 'application/json', '.webp': 'image/webp', '.png': 'image/png' }
const base = path.resolve(root)
const server = http.createServer((req, res) => {
  const file = path.join(base, decodeURIComponent(new URL(req.url, 'http://x').pathname))
  if (!file.startsWith(base) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) return res.writeHead(404).end()
  res.writeHead(200, { 'content-type': types[path.extname(file)] ?? 'application/octet-stream' })
  fs.createReadStream(file).pipe(res)
})
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'shot-'))
const display = process.env.SHOT_DISPLAY
const mode = display ? ['--ozone-platform=wayland', '--enable-features=Vulkan'] : ['--headless=new', '--use-angle=gl-egl']
const chrome = spawn(process.env.CHROME ?? '/usr/bin/google-chrome-stable', [
  ...mode, '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run',
  '--enable-unsafe-webgpu', '--ignore-gpu-blocklist',
  '--autoplay-policy=no-user-gesture-required', '--mute-audio', `--window-size=${width},${height}`, 'about:blank',
], { stdio: ['ignore', 'ignore', 'pipe'], env: display ? { ...process.env, WAYLAND_DISPLAY: display } : process.env })

let failed = false
try {
  const browserUrl = await new Promise((resolve, reject) => {
    let text = ''
    chrome.stderr.on('data', (d) => {
      text += d
      const m = text.match(/ws:\/\/\S+/)
      if (m) resolve(m[0])
    })
    setTimeout(() => reject(new Error('Chromium did not start:\n' + text)), 20000).unref()
  })
  const targets = await (await fetch(`http://${new URL(browserUrl).host}/json`)).json()
  const ws = new WebSocket(targets.find((t) => t.type === 'page').webSocketDebuggerUrl)
  await new Promise((resolve) => (ws.onopen = resolve))
  let id = 0
  const pending = new Map()
  const seen = new Set()
  const say = (kind, text) => {
    if (seen.has(text) || seen.size > 2) return
    seen.add(text)
    console.log(`[${kind}]`, text)
  }
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data)
    if (m.id) return pending.get(m.id)?.(m)
    if (m.method === 'Runtime.consoleAPICalled') say(m.params.type, m.params.args.map((a) => a.value ?? a.description).join(' '))
    if (m.method === 'Runtime.exceptionThrown') {
      failed = true
      console.log('[exception]', m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text)
    }
    if (m.method === 'Log.entryAdded') say('log', m.params.entry.text)
  }
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    pending.set(++id, (m) => (m.error ? reject(new Error(method + ': ' + m.error.message)) : resolve(m.result)))
    ws.send(JSON.stringify({ id, method, params }))
  })
  const run = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text)
    return r.result.value
  }
  await send('Runtime.enable')
  await send('Log.enable')
  await send('Page.enable')
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: `http://127.0.0.1:${server.address().port}/${page}` })
  const until = opt('until')
  if (until) {
    const deadline = Date.now() + 60000
    while (!(await run(until).catch(() => false))) {
      if (Date.now() > deadline) throw new Error('timed out waiting for ' + until)
      await sleep(100)
    }
  }
  await sleep(Number(opt('wait', '1000')))
  if (opt('eval')) console.log(JSON.stringify(await run(opt('eval')), null, 1))
  const shot = await send('Page.captureScreenshot', { format: 'png' })
  fs.writeFileSync(out, Buffer.from(shot.data, 'base64'))
  console.log('wrote', out)
} catch (error) {
  failed = true
  console.error(String(error))
} finally {
  chrome.kill()
  await new Promise((resolve) => (chrome.exitCode === null ? chrome.once('exit', resolve) : resolve()))
  server.close()
  server.closeAllConnections()
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5 })
  process.exitCode = failed ? 1 : 0
}

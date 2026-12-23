# metal

All the sound of the ride: an original death metal track (192 BPM, B standard, a 140 s loop), the
Westport ambience, the distance and ridge treatment, the drop and the effects. Everything is
synthesised here; `pkg/audio` is not used because its voices own heap storage, and this package keeps
its whole state in one JS-allocated block so `met_render` never allocates.

```sh
tools/build.sh metal
blood test metal
```

## Page protocol (`web/metal.js`)

```js
const node = await startMetal(audioContext)   // AudioContext({ sampleRate: 48000 }), in a click
```

`startMetal(audio, { seed, destination })` loads the worklet and `metal.wasm` (both next to
`metal.js`), connects the node and resolves when the sample bank is built (about 0.9 s).

To the node's port:

| Message | Meaning |
|---|---|
| `{type:'params', distance, occlusion, dark, engines, horde, master}` | all 0..1, missing fields keep their value, smoothed inside |
| `{type:'drop'}` | 0.5 s of silence, then the slam from bar 1 with an impact |
| `{type:'hit', kind, intensity, pan}` | 0 crash, 1 explosion, 2 air horn, 3 zombie splat |

From the port: `{type:'ready'}` once, then `{type:'beat', beat, level, time}` 62.5 times a second.
`beat` is the position in the 448-beat loop, `level` the kick envelope. `{type:'error', message}` on
a start failure.

Starting values: distance 1, occlusion 0, dark 0, engines 0, horde 0, master 1. After the drop,
`distance` and `occlusion` are ignored and the ambience is off.

## Exports

`met_size() -> u32`, `met_init(state, seed)`, `met_prepare(state) -> f32` (call until 1; each call
is under 1 ms), `met_params(state, distance, occlusion, dark, engines, horde, master)`,
`met_drop(state)`, `met_hit(state, kind, intensity, pan)`,
`met_render(state, leftPtr, leftLen, rightPtr, rightLen)`, `met_beat(state) -> f32`,
`met_level(state) -> f32`. For tools: `met_seek(state, bar)`, `met_solo(state, mask)`.

## Song

| Time | Bars | Section |
|---|---|---|
| 0:00 | 16 | slam, half time (the drop lands here) |
| 0:20 | 16 | tremolo riff over blast beats |
| 0:40 | 16 | chug verse, double kick |
| 1:00 | 8 | harmonised tremolo, blast beats |
| 1:10 | 8 | build: held chords, toms, snare roll, chromatic climb |
| 1:20 | 16 | solo, trills, dive bomb |
| 1:40 | 16 | breakdown with pinch squeals |
| 2:00 | 8 | chug verse |
| 2:10 | 8 | tremolo and blast, back to the slam |

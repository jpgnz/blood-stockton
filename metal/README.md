# metal

All the sound of the ride: original death metal and hardcore rave at 192 BPM (B standard), the local
ambience, the distance and ridge treatment, the drop and the effects. Everything is synthesised here;
`pkg/audio` is not used because its voices own heap storage, and this package keeps its whole state in
one JS-allocated block (about 10 MB) so `met_render` never allocates.

```sh
tools/build.sh metal                    # -> web/metal.wasm
blood test metal
node .scratch/metal/render.mjs all      # WAVs in .scratch/metal/out/ (renders .scratch/metal/new.wasm, or $WASM)
```

## Page protocol (`web/metal.js`)

```js
const node = await startMetal(audioContext)   // AudioContext({ sampleRate: 48000 }), in a click
```

`startMetal(audio, { seed, destination })` loads the worklet and `metal.wasm` (both next to
`metal.js`), connects the node and resolves when the sample bank is built (about 1.5 s).

To the node's port:

| Message | Meaning |
|---|---|
| `{type:'params', distance, occlusion, dark, engines, horde, master, river, surf, gulls, wind}` | all 0..1; missing fields keep their value; smoothed inside |
| `{type:'drop'}` | 0.5 s of silence, then beat 0 with an impact |
| `{type:'hit', kind, intensity, pan}` | 0 crash, 1 explosion, 2 air horn, 3 zombie splat |
| `{type:'seek', bar}` | for testing: jump to a bar counted from the drop |

From the port: `{type:'ready'}` once, then `{type:'beat', beat, level, time}` 62.5 times a second, and
`{type:'error', message}` if it cannot start.

- `beat` counts from the drop, four to a bar, and never wraps. It is negative during the silence.
  Before the drop it is the position in the far-off loop (0..192).
- `level` follows the kick drum (the gabber kick too). At the blast it goes to 1 and falls away over
  about 2 s.

Starting values: distance 1, wind 0.3, master 1, everything else 0. `river`, `surf`, `gulls` and `wind`
are independent layers the game sets from the camera position; gulls are only heard above 0. They are
not affected by the drop. `dark` is accepted but no longer does anything. After the drop `distance` and
`occlusion` are ignored.

## Exports

`met_size() -> u32`, `met_init(state, seed)`, `met_prepare(state) -> f32` (call until 1; each call is
about 1 ms at most), `met_params(state, distance, occlusion, dark, engines, horde, master, river, surf,
gulls, wind)`, `met_drop(state)`, `met_hit(state, kind, intensity, pan)`,
`met_render(state, leftPtr, leftLen, rightPtr, rightLen)`, `met_beat(state) -> f32`,
`met_level(state) -> f32`. For tools: `met_seek(state, bar)`, `met_solo(state, mask)`.

## Song map

Bars are counted from the drop. A bar is 1.25 s.

| Bars | Beats | Time | Act |
|---|---|---|---|
| 0-15 | 0 | 0:00 | battle: the slam |
| 16-23 | 64 | 0:20 | chug verse |
| 24-31 | 96 | 0:30 | tremolo over blast beats |
| 32-35 | 128 | 0:40 | harmonised tremolo |
| 36-43 | 144 | 0:45 | solo, trills, dive bomb |
| 44-47 | 176 | 0:55 | build |
| 48-71 | 192 | 1:00 | march: stomp, marching toms, war horns; up a semitone every 8 bars |
| 72-79 | 288 | 1:30 | fall: the band drops out; siren, falling roar, riser; beat 319 nearly silent |
| 80-83 | 320 | 1:40 | blast: detonation, ringing ears, debris; bar 83 winds up again |
| 84- | 336 | 1:45 | rave, a 64-bar loop |

The rave loop, in bars from 84: 0-15 drop (guitars, gabber kick, stabs, acid from 8), 16-23 acid and
chugs, 24-31 breakdown and build, 32-47 re-drop with a lead line (blast beats from 40), 48-55 metal
slam, 56-63 build back to the top.

Before the drop, bars 0-47 loop, filtered by distance.

## The guitar

Four tracks (two pairs, hard and half left and right), each its own player: three waveguide strings
with two polarisations, a sharp attack that settles, random pick position and strength, palm-mute
damping and thud, slides, pick scrapes and finger squeaks. Each goes through a boost pedal, three
preamp stages and a power stage at 4x oversampling with sag, and a cabinet made of parametric filters.
The tone was tuned by measurement against published recordings; nothing from them is
sampled or derived into impulse responses, and every riff is original.

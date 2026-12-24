# metal

All the sound of the ride: the song, with the distance and ridge treatment that makes it far away until the drop, and
the local ambience, the crowd and the effects. The song is a recording; everything else is synthesised here.
`pkg/audio` is not used because its voices own heap storage, and this package keeps its whole state in one
JS-allocated block (about 9 MB) so `met_render` never allocates.

```sh
tools/build.sh metal                    # -> web/metal.wasm
blood test metal
```

## Page protocol (`web/metal.js`)

```js
const song = await loadSong('data/nuclear-riff.flac')   // any time; about 50 MB once decoded
const node = await startMetal(audioContext, { song })  // AudioContext({ sampleRate: 48000 }), in a click
```

`startMetal(audio, { song, seed, destination })` loads the worklet and `metal.wasm` (both next to
`metal.js`), connects the node and resolves when the sample bank is built (about 1.5 s).

To the node's port:

| Message | Meaning |
|---|---|
| `{type:'params', distance, occlusion, dark, engines, horde, master, river, surf, gulls, wind}` | all 0..1; missing fields keep their value; smoothed inside |
| `{type:'drop'}` | 0.5 s of silence, then the song from beat 0 with an impact |
| `{type:'hit', kind, intensity, pan}` | 0 crash, 1 explosion, 2 air horn, 3 zombie splat |
| `{type:'seek', bar}` | jump to a bar counted from the drop, from anywhere; bar 0 is the drop without its silence |
| `{type:'cue', seconds}` | jump to a time in the ride, before the drop, even from after it |

`drop`, `seek` and `cue` can carry a number, `jump`. Every beat sent from then on has it too, so the page can tell which
beats are from before.

From the port: `{type:'ready'}` once, then `{type:'beat', beat, level, time, jump}` 62.5 times a second, and
`{type:'error', message}` if it cannot start.

- `beat` counts from the drop, four to a bar, and never wraps. It is negative before it.
- `level` jumps to 1 on every big hit and falls away, and does nothing while the drums rest. It comes from the beat
  map, because the recording is too dense to pick the kick drum out of. At the blast it falls away over about 2 s.

Starting values: distance 1, wind 0.3, master 1, everything else 0. `river`, `surf`, `gulls` and `wind`
are independent layers the game sets from the camera position; gulls are only heard above 0. They are
not affected by the drop. `dark` is accepted but no longer does anything. After the drop `distance` and
`occlusion` are ignored.

## Exports

`met_size() -> u32`, `met_init(state, seed)`, `met_prepare(state) -> f32` (call until 1; each call is
about 1 ms at most), `met_params(state, distance, occlusion, dark, engines, horde, master, river, surf,
gulls, wind)`, `met_drop(state)`, `met_hit(state, kind, intensity, pan)`,
`met_render(state, songPtr, songLen, leftPtr, leftLen, rightPtr, rightLen)`, `met_beat(state) -> f32`,
`met_level(state) -> f32`, `met_seek(state, bar)`, `met_cue(state, seconds)`. For tools: `met_solo(state, mask)`.

## The song

`web/data/nuclear-riff.flac` is a lossless copy of the master, which is not in the repository:

```sh
flac --best -e -p --no-padding -o web/data/nuclear-riff.flac "Nuclear Riff.wav"   # 48 kHz, 16-bit
```

`MARK` in `song.blood` ties seconds of the recording to beats of the ride. Everything else follows from it: change it, and
`FRAMES`, if the song is ever edited or remastered. DESIGN.md lists which moment starts which act; those beats are in
`STARTS` in `game/acts.blood` too.

After the drop the song never plays its slow ending: at `LOOP_FROM`, the end of the rave's last rest, it goes back to
`LOOP_TO`, the first drop, and `lap` counts how often. The last `SPLICE` frames before it fade into the ones before where
it goes, so both downbeats land whole. `beat` keeps counting up across it.

Beats were tracked from the onsets, then checked: between marks they stay within 0.03 s of evenly spaced. The first 33
seconds and the parts without drums are looser, and stretched a little so that what follows starts on a bar.

The song begins 6.7 s into the flight (`LEAD`), so that its first break ends as we cross the ridge. If the picture gets
there early or late, the half second of silence hides the jump.

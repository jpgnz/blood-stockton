# Stockton

A browser ride written in Blood. You start at the mouth of the Buller Gorge, fly over sunny Westport and
hear faint death metal on the wind. It gets louder up the coast. The Papahaua Range muffles it as you climb. When you cross the
ridge there is half a second of silence, then full volume, a black sky, a zombie horde and mining trucks
ramming each other at Stockton. A minute later they all march up to the coal plant, something falls out of the
sky on it, and there is a far bigger rave. The flight is automatic; once over the ridge you can look around freely.

As much as possible is Blood compiled to wasm32. JavaScript only boots, loads files and forwards
graphics, sound and input. No JS libraries. No company names or logos on anything: it is a real mine.

## Packages

| Folder | Namespace | What |
|---|---|---|
| `game/` | `game` | story, camera, renderer, WGSL, exports (`game.wasm`) |
| `sim/` | `sim` | zombies, trucks, particles (library used by `game`) |
| `models/` | `models` | meshes built in code (library used by `game`) |
| `metal/` | `metal` | all sound (`metal.wasm`, runs in an AudioWorklet) |
| `tools/` | | LINZ bake, screenshot tool |
| `web/` | | what gets published: `index.html`, `host.js`, `*.wasm`, `data/` |

`workspace.blood` ties the packages together. `tools/build.sh` builds both wasm files into `web/`.

## World space

Metres, right-handed: `x` = east, `y` = up (height above sea level), `z` = south.
`x = E - 1505680`, `z = 5386464 - N`, where E/N are NZTM (EPSG:2193). The mine centre is about (0, 837, 0).

## Terrain data (`web/data/`)

Heights are little-endian `u16`, `metres = v * 0.02 - 50`, row-major, north row first, gzip compressed
(`*.h16.gz`). Sea and nodata become 0 m. Imagery is WebP, north up, same extent as its heights.
`x0,z0` is the north-west corner. Samples sit at texel centres.

| Layer | x0, z0 | Extent | Heights | Imagery |
|---|---|---|---|---|
| `corridor` | -27728, -6016 | 32768 x 26624 m | 4096 x 3328 (8 m) | 8192 x 6656 (4 m), 4 x 2 tiles of 2048 x 3328: `corridor_{col}_{row}.webp` |
| `gorge` | -20352, 15616 | 4096 x 4096 m | 2048 x 2048 (2 m, DSM) | 4096 x 4096 (1 m) |
| `westport` | -23936, 6656 | 4096 x 4096 m | 2048 x 2048 (2 m, DSM) | 4096 x 4096 (1 m) |
| `mine` | -2048, -2048 | 4096 x 4096 m | 2048 x 2048 (2 m, DEM) | 4096 x 4096 (1 m) |
| `arena` | -200, -1808 | 1024 x 1024 m | uses `mine` | 4096 x 4096 (0.25 m) |
| `plant` | 104, -128 | 1024 x 1024 m | uses `mine` | 4096 x 4096 (0.25 m) |

`terrain.json` records the final extents, sizes, licences and attribution.

## Models

`@repr(C)` vertex, 32 bytes: `pos: [f32; 3]`, `nrm: [f32; 3]`, `color: u32` (RGBA8, sRGB, R in the low
byte), `part: u32` (low 8 bits: moving part, next 8 bits: material). Indices are `u32`, counter-clockwise
front faces. Models face `+x`, stand on `y = 0`, and are in metres.
Materials: 0 matte, 1 metal, 2 glowing, 3 skin, 4 rubber, 5 glass, 6 LED screen, 8 coal, 9 the balloon's head.

## Simulation instances

- Zombie, 32 bytes: `pos[3]`, `heading`, `phase`, `state`, `scale`, `seed` (all f32). State: 0 walk,
  1 run, 2 attack, 3 flung, 4 down, 5 headbang, 6 gaze, 7 rave.
- Truck, 64 bytes: `pos[3]`, `heading`, `pitch`, `roll`, `steer`, `wheel` (rotation), `tray` (0..1),
  `hp` (0..1), `flash`, `fire`, `seed`, `speed`, `wreck` (0 or 1), one spare (all f32).
- Particle, 32 bytes: `pos[3]`, `size`, `rgb[3]` (linear, may exceed 1 for glow), `alpha`.

Heading is radians about `+y`; heading 0 faces `+x`, positive turns towards `-z`.

## State

Blood has no globals. JS allocates one block with `blood_alloc(size, 16)`, zeroes it and passes the
pointer to every export, which takes it as `mut g: Game` (a `@repr(C)` struct of scalars and fixed
arrays).

## The acts

The song is "Nuclear Riff" (`web/data/nuclear-riff.flac`), and its beat clock runs everything. `beat` counts from the
drop, about 3.2 a second and 4 to a bar, and never wraps. The band's tempo drifts, so `MARK` in `metal/song.blood` says
where the beats of the recording really are. Every part works out where it is from `beat` alone.

| Bars | Beats | Song | Act | What happens |
|---|---|---|---|---|
| | | 0:00 | flight | the song plays from the top, far away; its first break ends as we reach the ridge |
| 0-47 | 0-191 | 1:35.6 | battle | the fight in the north pit |
| 48-79 | 192-319 | 2:34.8 | march | zombies and trucks stream up the haul road to the coal plant (CHPP) |
| 80-91 | 320-367 | 3:14.0 | | half time: they arrive |
| 92-97 | 368-391 | 3:29.3 | fall | the band rings out and one guitar is left: something is coming down from space |
| 98-103 | 392-415 | 3:37.4 | blast | it lands on the song's hardest hit: white-out, shockwave, mushroom cloud |
| 104- | 416- | 3:44.9 | rave | the thing was a stage, far bigger than the first. The biggest rave there has ever been |
| 116-119 | 464-479 | 3:59.7 | | the last rest |
| 120-151 | 480-607 | 0:35.5 | | back round to the first drop, which the flight only heard from far away, and on through the song again |
| 152- | 608- | 1:15.5 | | the heavy drop, and the way home appears |
| 288- | 1152- | 0:35.5 | | round again at the end of the last rest every 168 bars, for as long as anyone stays |

The rave never plays the song's slow ending (4:04.8 on) or its quiet first half minute: `LOOP_FROM`, `LOOP_TO` and `LAP` in
`metal/song.blood` say where it goes back round, with the same numbers in `game/acts.blood` (`LOOP_FROM`, `LOOP`). The sound engine fades the
last 10 ms before the end of the rest into the 10 ms before the first drop, so both downbeats land whole.

From half time on the big hits come every third beat (`HIT`), so they meet a bar line every third bar. Cut there.

Places, in world metres (`x`, `z`; ground heights come from the mine layer):

- Rave arena: centre (733, 458), radius about 110, ground about 795 m. It is the load-out pad, where the coal cones
  stand: about 200 m long and 130 m wide, with a bank up to 815 m along its south-west side.
- Second stage: centre (813, 509), at the end of the load-out conveyor, facing (-0.843, -0.537) back up it towards the
  plant. About 110 m wide, 75 m tall. Its footprint is 26 m in front, 43 m behind and 57 m to each side.
- Load-out gallery: overhead from about (605, 335) to (805, 462), 10-20 m up, with the cones under it. It runs
  parallel to the way the stage faces, 35 m to its left as you look at it.
- CHPP: main building about (594, 301), conveyors running south-west to about (470, 510) and south-east to
  about (795, 455), red load-out about (1045, 700). Mesh anchor (620, 400), `y` 795 m.
- March route: (407,-1289) (286,-1246) (293,-1119) (306,-985) (278,-851) (332,-728) (447,-646) (563,-565)
  (664,-464) (710,-337) (710,-195) (718,-50) (700,140) (690,270) (725,325) (780,375) (830,425) (845,470)
  (815,500) (765,480) (733,458).

Zombie states added: 6 gaze (standing, staring up at the sky, swaying), 7 rave (jumping with arms up; `phase`
is the beat cycle, feet leave the ground just after fract 0.0 and land at the next beat).

`Game.enter` in `game/acts.blood` starts each act once, on its first beat, by calling `sim.march`, `sim.gaze`,
`sim.blast` or `sim.rave`. The camera cuts in the same frame. The blast's first frames are pure white and the rave
opens on a hard cut, because the simulation moves zombies at both moments.

### The second stage

The ground behind it falls about 13 m at one corner, so it stands on a rubble platform. `heap` in the
terrain shader draws it and `heap_height` in `game/acts.blood` is the same shape for the camera: change both together.
It cracks open during bars 102 and 103, and one piece slams open on each big hit: beats 416, 419, 422, 425 and 428.
Nothing may assume it lines up with the axes: use `show.facing`, `doom_heading` or, for cameras, `Pad.at(ahead, across,
up)`, which counts metres in front of the stage and towards the gallery.

After every `sim.init`, `Game.settle` gives the simulation the plant's legs and poles (`sim.obstacles`) and its coal
cones (`sim.truck_obstacles`, for trucks only).

`heap_cones` raises the heights that the simulation and camera use, so zombies can climb the cones. The drawn ground
stays as it was, because the cones are part of the plant's mesh.

The rave's lights follow the song through `ENERGY` in `game/acts.blood`, 0..1 by the beat of the recording. The finale is
full on. Whenever the band rests it is nearly dark, with one searchlight and a few lasers, and black for the last beat
before everything comes back. The rave goes round the song from its first drop to the end of its last rest, so the lights
never have to sit through the slow ending.

The DJ is DJ GecKo, spelt exactly like that. The name is on the desk, on a sign over the gable and, for the first four
bars of every sixteen, on the wing screens. `NAME` in `game/battle_shaders.blood` holds its letters. `plant_show` paints
the rave onto the coal plant: washes up the walls, and lines where the stage's lasers sweep across them.

Colours that can cover the whole picture come from `WASHES`, which has no yellow or green. `party` can be any
colour, so it is only for lasers, lamps and glowsticks. Large lights follow `pulse`, which lands on every second kick:
nothing may flash over a large part of the picture more than three times a second.

### The balloon

A hot air balloon that is a man's head flies laps of the load-out pad during the rave, with twelve ravers in
the basket. `models/balloon.blood` sculpts it to match photographs. `mdl_flesh` is the skull, jaw, nose, lids and lips
as distances to solid shapes melted together; `mdl_head_skin` draws a net tight over it, `mdl_complexion` colours it, and
the hair, beard and brows are thousands of separate tufts. The photographs are not published, and neither is his name.

`balloon_at` in `game/balloon.blood` works out where it is from the beat alone. A lap takes 32 bars, starting
behind the crowd and coming in on the right of the stage. It stays clear of the stage, the gallery and the light poles,
and `clear_of_balloon` keeps the other cameras out of his head.

A follow spot lights him from beside the camera so that his face always reads, and the burner warms him from inside with
a blast every two bars. `burn` is in both `game/balloon.blood` and the shaders: change both together. The ravers aboard
are drawn with the crowd, so its buffer has room for `RIDERS` more.

### Going home

On the heavy drop a minute into the rave (beat 608, 1:15.5 of the recording), "Return to day shift..." appears at the bottom left. It fades to black, closes the
audio and calls `gm_reset`, which puts everything back to the start.

### The scene selector

Six dashes at the bottom, the flight and then the acts. `Host.progress` says which one is filling and how full it is: by
time over `FLIGHT` before the drop, by beat after it, and up to the way home in the rave.

Clicking one calls `gm_go`, which resets everything and flies the whole flight in a few milliseconds, because nothing else
moves until the ridge. Playing out the acts would take seconds, so `Game.open_on` goes straight to the act's first beat
instead. Only the fall and the blast depend on what came before: `sim.march_on` and `sim.gaze_on` put everyone about where
they would have been. If an act starts to depend on an earlier one, `open_on` has to know.

The music follows with a `seek` or a `cue`. Each jump has a number that comes back with the beats, so late ones from
before it are ignored.

## Camera

`game/camera.blood` holds every shot. `Camera.plan` says which shot starts on which bar. Position and direction follow
critically damped springs, so the only jumps are cuts. `node tools/trace.mjs` flies the ride and reports any others;
it counts the cut into the rave as a jerk because the two shots are close together.

A visitor takes the camera by dragging, flying or zooming. The sequence carries on underneath (`Camera.keep_time`), so
"Reset camera", Escape or nine idle seconds cut to whatever it would be showing now. Every new act takes the camera
back too, and ignores held keys and drags until they are let go, so nobody misses what happens next.

`lens` narrows the view for a shot, to bring the coal plant up behind the crowd. At least half of the rave's shots show
both the plant and the stage: keep it that way.

## Ambience

Levels sent to the sound engine, each 0..1: `river`, `surf`, `gulls`, `wind`. `listen` in `game/places.blood` works
them out from the distance to the river and the coast. Gulls are only heard when some are near and in view. The levels
are low on purpose, so that the far-off music can be heard under them from the start.

## Testing

`?t=SECONDS` starts the ride that far in when you press the button, with the music at the matching bar.
`?t=SECONDS&hold` shows that moment frozen. `?scale=1` turns off high-DPI rendering.

| Seconds | Act |
|---|---|
| 0 | the gorge |
| 102 | the drop |
| 162 | march |
| 202 | half time |
| 217 | fall |
| 225 | blast |
| 232 | rave |
| 247 | rest |
| 252 | back round to the first drop |
| 292 | the heavy drop, and "Return to day shift" appears |
| 462 | round again |

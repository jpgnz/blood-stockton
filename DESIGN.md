# Stockton

A browser ride written in Blood. You start at the mouth of the Buller Gorge, fly over sunny Westport and
hear faint death metal on the wind. It gets louder up the coast. The Papahaua Range muffles it as you climb. When you cross the
ridge there is half a second of silence, then full volume, a black sky, a zombie horde and mining trucks
ramming each other at Stockton. The flight is automatic; once over the ridge you can look around freely.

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

`terrain.json` records the final extents, sizes, licences and attribution.

## Models

`@repr(C)` vertex, 32 bytes: `pos: [f32; 3]`, `nrm: [f32; 3]`, `color: u32` (RGBA8, sRGB, R in the low
byte), `part: u32` (low 8 bits: moving part, next 8 bits: material). Indices are `u32`, counter-clockwise
front faces. Models face `+x`, stand on `y = 0`, and are in metres.
Materials: 0 matte, 1 metal, 2 glowing, 3 skin, 4 rubber, 5 glass.

## Simulation instances

- Zombie, 32 bytes: `pos[3]`, `heading`, `phase`, `state`, `scale`, `seed` (all f32). State: 0 walk,
  1 run, 2 attack, 3 flung, 4 down, 5 headbang.
- Truck, 64 bytes: `pos[3]`, `heading`, `pitch`, `roll`, `steer`, `wheel` (rotation), `tray` (0..1),
  `hp` (0..1), `flash`, `fire`, `seed`, `speed`, `wreck` (0 or 1), one spare (all f32).
- Particle, 32 bytes: `pos[3]`, `size`, `rgb[3]` (linear, may exceed 1 for glow), `alpha`.

Heading is radians about `+y`; heading 0 faces `+x`, positive turns towards `-z`.

## State

Blood has no globals. JS allocates one block with `blood_alloc(size, 16)`, zeroes it and passes the
pointer to every export, which takes it as `mut g: Game` (a `@repr(C)` struct of scalars and fixed
arrays).

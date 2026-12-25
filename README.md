# Stockton

It's a lovely day on the West Coast, and Day Shift has just knocked off...

![A huge skull-faced stage with lasers, a crowd of zombies and coal heaps in front of it](docs/stage.jpg)

A ride for the browser, written in [Blood](https://github.com/anomalyco/blood). You fly out of the Buller
Gorge, over Westport and up the coast, with death metal somewhere on the wind. Then you cross the
Papahaua Range, and night shift starts. Stay to the end: something is coming down from space, and
DJ GecKo is on it.

**Loud, with flashing lights.**

## Run it

Serve the `web` folder and open it in a recent desktop Chrome or Edge. It needs WebGPU.

```sh
python3 -m http.server 8666 --directory web
```

The download is about 88 MB: 58 MB of terrain and 30 MB of music. To put it online, see [Deploy it](#deploy-it), or
upload `web` to any static host with HTTPS.

| Control | Does |
|---|---|
| Drag | look around |
| W A S D | fly, once you are over the ridge |
| Q, E | down, up |
| Shift | faster |
| Scroll | zoom |
| Escape, or "Reset camera" | back to the show |
| Space, P, or the pause button | pause or resume |
| The dashes at the bottom | how far through each scene you are; click one to go to its start |

Leave the controls alone for a few seconds and the camera goes back to cutting to the music.
Add `?t=192` to the address to start that many seconds in.

## How it works

Blood compiles to WebAssembly and does nearly everything: the renderer and its shaders, the flight, the
zombies and trucks, the 3D models and all of the sound except the song. There are no 3D or audio libraries or
model files, and "Nuclear Riff" is the only recording. `web/host.js` and `web/metal.js` only pass graphics, sound, files and input between Blood and
the browser.

| Folder | What |
|---|---|
| `game` | story, camera, renderer, shaders |
| `sim` | zombies, trucks, particles |
| `models` | trucks, zombies, stage and props, built in code |
| `metal` | plays the song and makes every other sound |
| `tools` | build, terrain bake, screenshots |
| `web` | what gets published |

`DESIGN.md` has the coordinates and data formats.

## Build it

Made with Blood 0.0.22, plus `lld`.

```sh
tools/build.sh                # game.wasm and metal.wasm into web/
blood test sim                # also models and metal
node tools/trace.mjs          # flies the ride and reports any camera jerks
tools/sheet.sh out.png 0 30 110   # screenshots at those seconds
```

`tools/bake/README.md` explains how the terrain is made. You only need it to change the area covered.

## Deploy it

Every push to `main` is tested, built and published as a container for Intel and ARM servers. On a server
with Docker, put `deploy/docker/compose.yaml` in a folder and run this there, and again to update:

```sh
docker compose pull
docker compose up -d
```

It serves plain HTTP on port 8080. Put a proxy with HTTPS in front, such as Caddy or a Cloudflare Tunnel:
browsers turn WebGPU off without HTTPS, except on localhost. `.env.example` shows how to change the port or
stay on one version.

To release a version, push a tag such as `v0.0.1`. To try the container before publishing, run this in
`deploy/docker`:

```sh
docker compose -f compose.yaml -f compose.local.yaml up -d --build
```

## Credits

Terrain and imagery: LiDAR elevation (2020-2024) and aerial photos (2024-2026) © West Coast Regional
Council, hosted by Toitū Te Whenua LINZ, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Resampled and recoloured, with the sea filled in.

The battle is made up. The mine is real, and has nothing to do with this.

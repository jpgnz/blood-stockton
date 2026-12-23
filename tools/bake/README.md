# Terrain bake

Builds `web/data/` from LINZ open data (anonymous HTTPS, only the windows needed are read).

```sh
python3 -m venv .scratch/linz/venv            # system GDAL lacks the LERC codec
.scratch/linz/venv/bin/pip install rasterio numpy pillow scipy
for s in fetch bake path verify; do .scratch/linz/venv/bin/python tools/bake/$s.py; done
```

| Script | Does |
|---|---|
| `fetch.py` | caches source windows in `.scratch/linz/cache` (delete it after changing an extent) |
| `bake.py` | heights, imagery, `terrain.json` |
| `path.py` | `path.json`, the flight, checked for clearance and line of sight |
| `verify.py` | decodes the outputs, asserts, renders previews into `.scratch/linz/preview` |

Extents, including the arena and the coal plant yard, are in `common.py`. The arena is the working north pit: bare benches,
coal stockpiles, no lake.

- The corridor is DSM (bush canopy), but equals the mine DEM inside the mine patch, blending
  over the 128 m outside it.
- Ground below 1.5 m joined to the open sea is sea (exactly 0).
- Where the aerials stop inside the surf it is carried along the coast; further out they fade to a
  flat sea colour. No other imagery is needed: the
  2024-2026 survey covers all land.
- Heights are rounded to 10 cm (corridor), 6 cm (westport) and 2 cm (mine) to compress better.

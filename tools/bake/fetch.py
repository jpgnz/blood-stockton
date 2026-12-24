"""Read every source window needed by the bake into .scratch/linz/cache (skips what exists)."""
import json
import time

from common import ARENA, PLANT, CACHE, COLLAR, ELEV, FLIGHT_SIZE, FLIGHT_TILES, IMAGERY, LAYERS, mosaic, mosaic_best, np


def fetch(name, bucket, prefix, x0, z0, w, d, res, bands):
    path = CACHE / f"{name}.npz"
    if path.exists():
        return
    t = time.time()
    a, ok, used = mosaic(bucket, prefix, x0, z0, w, d, res, bands)
    np.savez(path, a=a, ok=ok, used=json.dumps(used))
    print(f"{name}: {len(used)} sheets, {ok.mean():.1%} covered, {time.time() - t:.0f} s", flush=True)


def fetch_best(name, x0, z0, w, d, res):
    path = CACHE / f"{name}.npz"
    if path.exists():
        return
    t = time.time()
    a, ok, used = mosaic_best(x0, z0, w, d, res)
    np.savez(path, a=a, ok=ok, used=json.dumps(used))
    print(f"{name}: {len(used)} sheets, {ok.mean():.1%} covered, {time.time() - t:.0f} s", flush=True)


def main():
    for name, (x0, z0, w, d, hres, _) in LAYERS.items():
        kind = "dem" if name == "mine" else "dsm"
        fetch(f"{name}_{kind}", ELEV[0], ELEV[1].format(kind), x0, z0, w, d, hres, 1)
    # ground heights around the mine patch, for the corridor blend
    x0, z0, w, d, _, _ = LAYERS["mine"]
    fetch("collar_dem", ELEV[0], ELEV[1].format("dem"), x0 - COLLAR, z0 - COLLAR,
          w + 2 * COLLAR, d + 2 * COLLAR, LAYERS["corridor"][4], 1)
    regions = {n: (v[0], v[1], v[2], v[3], v[5]) for n, v in LAYERS.items()}
    regions["arena"] = (*ARENA, 0.25)
    regions["plant"] = (*PLANT, 0.25)
    for name, (x0, z0, w, d, res) in regions.items():
        if name == "corridor":
            fetch(f"{name}_img", "nz-imagery", IMAGERY, x0, z0, w, d, res, 3)
        else:
            fetch_best(f"{name}_img", x0, z0, w, d, res)
    for i, (fx0, fz0, sz) in enumerate(FLIGHT_TILES):
        fetch_best(f"flight_{i:02d}_img", fx0, fz0, sz, sz, sz / FLIGHT_SIZE)


if __name__ == "__main__":
    main()

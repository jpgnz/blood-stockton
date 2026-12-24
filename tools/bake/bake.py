"""Turn the cached source windows into web/data. Run fetch.py first."""
import gzip
import json

from PIL import Image
from scipy import ndimage

from common import ARENA, PLANT, CACHE, COLLAR, ELEV, FLIGHT_SIZE, FLIGHT_TILES, IMAGERY, IMAGERY_URBAN, LAYERS, OUT, np, url

SEA_BELOW = 1.5          # m; lower ground joined to the open sea is sea
H_STEP = {"corridor": 5, "westport": 3, "gorge": 3, "mine": 1}       # in 2 cm units, to compress better
QUALITY = {"corridor": 88, "westport": 92, "gorge": 91, "mine": 91, "arena": 92, "plant": 91, "flight": 91}
TILES = (4, 2)


def load(name):
    z = np.load(CACHE / f"{name}.npz")
    return z["a"], z["ok"], json.loads(str(z["used"]))


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def surface(name, res, coastal=True):
    """DSM with the sea at exactly 0 and holes on land filled. Returns (heights, sea mask)."""
    a, ok, _ = load(name)
    h = a[0]
    labels, _ = ndimage.label(~ok | (h < SEA_BELOW))
    sea = (labels == labels[0, 0]) & coastal
    # breaking waves leave little islands of returns offshore
    labels, n = ndimage.label(~sea)
    ids = np.arange(1, n + 1)
    area = ndimage.sum_labels(np.ones_like(h), labels, ids) * res * res
    top = ndimage.maximum(np.where(ok, h, 0), labels, ids)
    sea |= np.isin(labels, ids[(area < 5000) & (top < 4)]) & coastal
    holes = ~ok & ~sea
    if holes.any():
        j, i = ndimage.distance_transform_edt(~ok, return_distances=False, return_indices=True)
        h = np.where(holes, h[j, i], h)
    print(f"{name}: sea {sea.mean():.1%}, filled land holes {holes.sum()} samples")
    return np.where(sea, 0, np.maximum(h, 0)).astype(np.float32), sea


def corridor_heights(mine):
    x0, z0, w, d, res, _ = LAYERS["corridor"]
    h, sea = surface("corridor_dsm", res)
    mx0, mz0, mw, md, mres, _ = LAYERS["mine"]
    n, c = mw // res, COLLAR // res
    f = res // mres
    ground, ok, _ = load("collar_dem")
    assert ok.all()
    ground = ground[0].copy()
    ground[c:c + n, c:c + n] = mine.reshape(n, f, n, f).mean((1, 3))
    # weight of the ground model: 1 in the mine patch, 0 from COLLAR metres outside it
    u = (np.arange(n + 2 * c) + 0.5) * res - COLLAR
    out = np.maximum(np.maximum(-u, u - mw), 0)
    weight = 1 - smooth(0, COLLAR, np.maximum(out[None, :], out[:, None]))
    j, i = (mz0 - z0) // res - c, (mx0 - x0) // res - c
    part = h[j:j + n + 2 * c, i:i + n + 2 * c]
    part += (ground - part) * weight
    return h, sea


def encode(h, step):
    v = np.round((h + 50) / 0.02)
    v = np.round((v - 2500) / step) * step + 2500
    return v.astype("<u2")


def write_heights(name, h):
    path = OUT / f"{name}.h16.gz"
    path.write_bytes(gzip.compress(encode(h, H_STEP[name]).tobytes(), 9, mtime=0))


def extend_surf(img, ok, offshore, res):
    """The aerials stop in places inside the surf: carry it along the coast into those notches."""
    smoothed = ndimage.gaussian_filter(offshore.astype(np.float32), 100)
    gj, gi = np.gradient(smoothed)
    j, i = np.nonzero(~ok & (offshore < 600))
    norm = np.maximum(np.hypot(gj[j, i], gi[j, i]), 1e-6)
    tj, ti = gi[j, i] / norm, -gj[j, i] / norm
    todo = np.ones(len(j), bool)
    donors = ok.copy()
    for shift in [s * sign for s in range(100, 1601, 100) for sign in (1, -1)]:
        dj = np.clip(np.round(j + tj * shift / res).astype(int), 0, ok.shape[0] - 1)
        di = np.clip(np.round(i + ti * shift / res).astype(int), 0, ok.shape[1] - 1)
        use = todo & donors[dj, di] & (np.abs(offshore[dj, di] - offshore[j, i]) < 30)
        img[:, j[use], i[use]] = img[:, dj[use], di[use]]
        ok[j[use], i[use]] = True
        todo &= ~use
    print(f"surf carried into {(~todo).sum()} of {len(j)} missing near-shore pixels")


class Sea:
    """Offshore colour: real surf near the coast, fading to flat deep water. Shared by all layers."""

    def __init__(self, sea8, img, ok):
        self.x0, self.z0, _, _, _, self.res = LAYERS["corridor"]
        sea = sea8.repeat(2, 0).repeat(2, 1)
        assert not (~ok & ~sea).any(), "imagery gap over land"
        offshore = ndimage.distance_transform_edt(sea) * self.res
        extend_surf(img, ok, offshore, self.res)
        gap = ndimage.distance_transform_edt(ok) * self.res
        # the imagery edge is faded out too, over a shorter distance close to the surf
        fade = np.clip(offshore * 1.2, 150, 700)
        w = np.maximum(smooth(350, 1300, offshore), 1 - smooth(0, 1, gap / fade))
        self.weight = np.where(sea, w, 0).astype(np.float32)
        sample = sea & ok & (offshore > 900) & (offshore < 1800)
        self.colour = np.median(img[:, sample], axis=1) * [0.80, 0.84, 0.90]
        self.noise = ndimage.gaussian_filter(
            np.random.default_rng(1).standard_normal(self.weight.shape).astype(np.float32), 24) * 90
        print("sea colour before tone curve", self.colour.round())

    def apply(self, img, ok, x0, z0, res):
        ny, nx = ok.shape
        for j in range(0, ny, 512):
            z = z0 + (np.arange(j, min(j + 512, ny)) + 0.5) * res
            x = x0 + (np.arange(nx) + 0.5) * res
            at = np.meshgrid((z - self.z0) / self.res - 0.5, (x - self.x0) / self.res - 0.5,
                             indexing="ij")
            w = ndimage.map_coordinates(self.weight, at, order=1, mode="nearest")
            w = np.where(ok[j:j + 512], w, 1)
            if not w.any():
                continue
            noise = ndimage.map_coordinates(self.noise, at, order=1, mode="nearest")
            for b in range(3):
                band = img[b, j:j + 512]
                deep = self.colour[b] + noise
                band[...] = np.clip(band + (deep - band) * w + 0.5, 0, 255)


def tone(img):
    """One mild lift, contrast and saturation curve for every layer. In place, (3, h, w)."""
    x = np.linspace(0, 1, 256) ** 0.88
    lut = np.clip((x + 0.18 * (x * x * (3 - 2 * x) - x)) * 255 + 0.5, 0, 255).astype(np.uint8)
    for j in range(0, img.shape[1], 512):
        a = lut[img[:, j:j + 512]].astype(np.float32)
        grey = 0.299 * a[0] + 0.587 * a[1] + 0.114 * a[2]
        img[:, j:j + 512] = np.clip(grey + (a - grey) * 1.12 + 0.5, 0, 255).astype(np.uint8)


def save_webp(img, name, quality):
    Image.fromarray(img.transpose(1, 2, 0)).save(OUT / name, "WEBP", quality=quality, method=6)


def main():
    a, ok, _ = load("mine_dem")
    assert ok.all()
    mine = a[0]
    corridor, sea8 = corridor_heights(mine)
    westport, _ = surface("westport_dsm", 2)
    gorge, _ = surface("gorge_dsm", 2, coastal=False)
    heights = {"corridor": corridor, "westport": westport, "gorge": gorge, "mine": mine}
    for name, h in heights.items():
        write_heights(name, h)

    img, ok, used = load("corridor_img")
    sea = Sea(sea8, img, ok)
    sheets = set(used)
    meta = {"heightScale": {"metres": "v * 0.02 - 50", "type": "u16le", "compression": "gzip"},
            "axes": "x east, z south, y up; x = E - 1505680, z = 5386464 - N (EPSG:2193)",
            "layers": {}}
    for name, (x0, z0, w, d, hres, ires) in {**LAYERS, "arena": (*ARENA, None, 0.25),
                                                    "plant": (*PLANT, None, 0.25)}.items():
        if name != "corridor":
            img, ok, used = load(f"{name}_img")
            sheets |= set(used)
        sea.apply(img, ok, x0, z0, ires)
        tone(img)
        nx, ny = img.shape[2], img.shape[1]
        layer = {"x0": x0, "z0": z0, "width": w, "depth": d}
        if hres:
            layer["heights"] = {"file": f"{name}.h16.gz", "width": w // hres, "height": d // hres,
                                "metresPerSample": hres}
        else:
            layer["heights"] = {"layer": "mine"}
        cols, rows = TILES if name == "corridor" else (1, 1)
        tw, th = nx // cols, ny // rows
        files = []
        for r in range(rows):
            for c in range(cols):
                file = f"{name}_{c}_{r}.webp" if name == "corridor" else f"{name}.webp"
                save_webp(np.ascontiguousarray(img[:, r * th:(r + 1) * th, c * tw:(c + 1) * tw]),
                          file, QUALITY[name])
                files.append(file)
        layer["imagery"] = {"files": files, "columns": cols, "rows": rows, "tileWidth": tw,
                            "tileHeight": th, "metresPerPixel": ires}
        meta["layers"][name] = layer
        print(name, "done", flush=True)

    # Flight-path & haul-road high-resolution tile array (2048x2048 per layer).
    flight_meta = []
    for i, (fx0, fz0, sz) in enumerate(FLIGHT_TILES):
        fres = sz / FLIGHT_SIZE
        fimg, fok, fused = load(f"flight_{i:02d}_img")
        sheets |= set(fused)
        sea.apply(fimg, fok, fx0, fz0, fres)
        tone(fimg)
        fname = f"flight_{i:02d}.webp"
        save_webp(np.ascontiguousarray(fimg), fname, QUALITY["flight"])
        flight_meta.append({"file": fname, "x0": fx0, "z0": fz0, "size": sz, "metresPerPixel": fres})
    meta["flight"] = {"tileSize": FLIGHT_SIZE, "tiles": flight_meta}
    print(f"flight ({len(flight_meta)} tiles) done", flush=True)

    # flattest circle of the arena, chosen with the mine DEM
    meta["layers"]["arena"]["flatCircle"] = flat_circle(mine)
    licensor = "West Coast Regional Council"
    host = "Toitū Te Whenua Land Information New Zealand"
    elev = url(ELEV[0], ELEV[1])
    meta["sources"] = [
        {"title": "West Coast LiDAR 1m DEM (2020-2024)", "url": elev.format("dem") + "collection.json"},
        {"title": "West Coast LiDAR 1m DSM (2020-2024)", "url": elev.format("dsm") + "collection.json"},
        {"title": "West Coast 0.2m Rural Aerial Photos (2024-2026)",
         "url": url("nz-imagery", IMAGERY) + "collection.json"},
        {"title": "Buller 0.075m Urban Aerial Photos (2024-2025)",
         "url": url("nz-imagery", IMAGERY_URBAN) + "collection.json"},
    ]
    for s in meta["sources"]:
        s.update(licence="CC BY 4.0", licensor=licensor, host=host)
    meta["attribution"] = (
        "LiDAR elevation (2020-2024) and aerial photos (2024-2026) © West Coast Regional Council, "
        "hosted by Toitū Te Whenua LINZ, CC BY 4.0 (creativecommons.org/licenses/by/4.0). "
        "Resampled, recoloured and sea filled in.")
    (OUT / "terrain.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")


def flat_circle(mine, r=150):
    """Centre of the flattest circle of radius r inside the arena."""
    x0, z0, w, d = ARENA
    mx0, mz0 = LAYERS["mine"][:2]
    i, j = (x0 - mx0) // 2, (z0 - mz0) // 2
    h = mine[j:j + d // 2, i:i + w // 2].astype(float)
    gy, gx = np.gradient(h, 2)
    steep = np.degrees(np.arctan(np.hypot(gx, gy)))
    best = None
    k = r // 2
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    inside = xx * xx + yy * yy <= k * k
    for cj in range(k, h.shape[0] - k, 4):
        for ci in range(k, h.shape[1] - k, 4):
            v = h[cj - k:cj + k + 1, ci - k:ci + k + 1][inside]
            s = steep[cj - k:cj + k + 1, ci - k:ci + k + 1][inside]
            score = (s < 8).mean() - v.std() / 10
            if best is None or score > best[0]:
                best = (score, {
                    "x": x0 + ci * 2 + 1, "z": z0 + cj * 2 + 1, "radius": r,
                    "height": round(float(np.median(v)), 1),
                    "heightMin": round(float(v.min()), 1), "heightMax": round(float(v.max()), 1),
                    "heightStd": round(float(v.std()), 1),
                    "medianSlopeDeg": round(float(np.median(s)), 1),
                    "fractionUnder8Deg": round(float((s < 8).mean()), 2)})
    return best[1]


if __name__ == "__main__":
    main()

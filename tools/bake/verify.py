"""Decode web/data as a client would, assert it matches DESIGN.md and render previews."""
import gzip
import json

from PIL import Image, ImageDraw
from scipy import ndimage

from common import OUT, PREVIEW, np

Image.MAX_IMAGE_PIXELS = None
meta_all = json.loads((OUT / "terrain.json").read_text())
meta = meta_all["layers"]
flight = json.loads((OUT / "path.json").read_text())

SPEC = {  # x0, z0, extent, heights, imagery
    "corridor": (-27728, -6016, (32768, 26624), (4096, 3328), (8192, 6656)),
    "gorge": (None, None, (4096, 4096), (2048, 2048), (4096, 4096)),
    "westport": (None, None, (4096, 4096), (2048, 2048), (4096, 4096)),
    "mine": (-2048, -2048, (4096, 4096), (2048, 2048), (4096, 4096)),
    "arena": (None, None, (1024, 1024), None, (4096, 4096)),
    "plant": (None, None, (1024, 1024), None, (4096, 4096)),
}


def decode(name):
    m, (x0, z0, extent, hs, ims) = meta[name], SPEC[name]
    assert (m["width"], m["depth"]) == extent
    assert (m["x0"], m["z0"]) == (x0, z0) if x0 is not None else m["x0"] % 8 == 0 == m["z0"] % 8
    h = None
    if hs:
        raw = gzip.decompress((OUT / f"{name}.h16.gz").read_bytes())
        assert len(raw) == hs[0] * hs[1] * 2
        h = np.frombuffer(raw, "<u2").reshape(hs[1], hs[0]) * 0.02 - 50
    im = m["imagery"]
    tiles = [[Image.open(OUT / im["files"][r * im["columns"] + c]).convert("RGB")
              for c in range(im["columns"])] for r in range(im["rows"])]
    img = np.vstack([np.hstack([np.asarray(t) for t in row]) for row in tiles])
    assert img.shape == (ims[1], ims[0], 3), img.shape
    if name == "corridor":
        assert all(t.size == (2048, 3328) for row in tiles for t in row)
    return h, img


data = {n: decode(n) for n in SPEC}
cor, mine, west = data["corridor"][0], data["mine"][0], data["westport"][0]


def sample(name, x, z):
    h, m = data[name][0], meta[name]
    res = m["width"] / h.shape[1]
    return ndimage.map_coordinates(h, [(np.atleast_1d(z) - m["z0"]) / res - 0.5,
                                       (np.atleast_1d(x) - m["x0"]) / res - 0.5], order=1,
                                   mode="nearest")


def report(label, d):
    d = np.abs(d)
    print(f"{label}: max {d.max():.3f} m, mean {d.mean():.3f} m, p99 {np.percentile(d, 99):.3f} m")


print("sizes and extents ok")
if "flight" in meta_all:
    ftiles = meta_all["flight"]["tiles"]
    tsize = meta_all["flight"]["tileSize"]
    for t in ftiles:
        im = Image.open(OUT / t["file"])
        assert im.size == (tsize, tsize), (t["file"], im.size)
    print(f"flight array ok: {len(ftiles)} tiles @ {tsize}x{tsize}")
# corridor texels against the mine patch
i0, j0 = (-2048 + 27728) // 8, (-2048 + 6016) // 8
inner = cor[j0:j0 + 512, i0:i0 + 512]
box = mine.reshape(512, 4, 512, 4).mean((1, 3))
diff = inner - box
report("corridor - mine (4x4 mean), border ring",
       np.r_[diff[0], diff[-1], diff[:, 0], diff[:, -1]])
report("corridor - mine (4x4 mean), whole patch", diff)
report("corridor - mine (4x4 mean), central 512 m", diff[224:288, 224:288])
assert np.abs(diff).max() < 0.15
# what a renderer sees exactly on the patch edge: both layers sampled bilinearly
t = np.linspace(-2040, 2040, 2000)
e = np.full_like(t, 2047.0)
edge = [(t, -e), (t, e), (-e, t), (e, t)]
report("bilinear corridor - bilinear mine on the border",
       np.concatenate([sample("corridor", *p) - sample("mine", *p) for p in edge]))
report("bilinear corridor - mine at centre",
       sample("corridor", [0], [0]) - sample("mine", [0], [0]))
# continuity of the corridor just outside the patch
report("corridor step across the mine border (adjacent texels)",
       np.r_[cor[j0, i0:i0 + 512] - cor[j0 - 1, i0:i0 + 512],
             cor[j0 + 511, i0:i0 + 512] - cor[j0 + 512, i0:i0 + 512],
             cor[j0:j0 + 512, i0] - cor[j0:j0 + 512, i0 - 1],
             cor[j0:j0 + 512, i0 + 511] - cor[j0:j0 + 512, i0 + 512]])
report("westport patch - corridor (4x4 mean)",
       west.reshape(512, 4, 512, 4).mean((1, 3))
       - cor[(meta["westport"]["z0"] + 6016) // 8:][:512, (meta["westport"]["x0"] + 27728) // 8:][:, :512])

town = sample("westport", -21822, 9871)[0]
crest = flight["ridge"]
print(f"Westport town {town:.2f} m, ridge crossing {sample('corridor', crest['x'], crest['z'])[0]:.1f} m, "
      f"mine centre {sample('mine', 0, 0)[0]:.1f} m")
assert 1.5 < town < 6 and 900 < sample("corridor", crest["x"], crest["z"])[0] < 1000
assert 830 < sample("mine", 0, 0)[0] < 845
assert cor.min() == 0 and west.min() == 0 and cor[0, 0] == 0
for n, h in (("corridor", cor), ("westport", west), ("mine", mine)):
    print(f"{n}: {h.min():.1f} to {h.max():.1f} m, exactly-zero share {(h == 0).mean():.1%}")


def shade(h, res):
    gy, gx = np.gradient(h, res)
    return np.clip(0.55 + 0.65 * (0.7 + (gx + gy) * 0.5) / np.sqrt(1 + gx * gx + gy * gy), 0.4, 1.35)


def lit(name, step=1):
    """Imagery at height resolution, hillshaded from the north-west."""
    h, img = data[name]
    img = np.asarray(Image.fromarray(img).resize(h.shape[::-1], Image.BOX))
    res = meta[name]["width"] / h.shape[1]
    s = shade(h[::step, ::step], res * step)
    return np.clip(img[::step, ::step] * s[..., None], 0, 255).astype(np.uint8)


def save(a, name, width=None):
    im = Image.fromarray(a) if isinstance(a, np.ndarray) else a
    if width:
        im = im.resize((width, round(width * im.height / im.width)), Image.LANCZOS)
    im.convert("RGB").save(PREVIEW / f"{name}.jpg", quality=88)


big = lit("corridor")
over = Image.fromarray(big)
d = ImageDraw.Draw(over)
px = lambda x, z: ((x + 27728) / 8, (z + 6016) / 8)
for n, c in (("westport", "yellow"), ("gorge", "orange"), ("mine", "white"), ("arena", "red"), ("plant", "cyan")):
    m = meta[n]
    d.rectangle([px(m["x0"], m["z0"]), px(m["x0"] + m["width"], m["z0"] + m["depth"])],
                outline=c, width=5)
pts = [px(w["x"], w["z"]) for w in flight["waypoints"]]
d.line(pts, fill="orange", width=6)
for i, (x, y) in enumerate(pts):
    d.ellipse([x - 9, y - 9, x + 9, y + 9], fill="orange")
    d.text((x + 8, y + 4), str(i), fill="white", font_size=34)
save(over, "overview", 1800)
save(lit("westport"), "westport_shaded", 1400)
save(lit("mine"), "mine_shaded", 1400)
arena = Image.fromarray(data["arena"][1])
d = ImageDraw.Draw(arena)
m, c = meta["arena"], meta["arena"]["flatCircle"]
cx, cz, r = (c["x"] - m["x0"]) * 4, (c["z"] - m["z0"]) * 4, c["radius"] * 4
d.ellipse([cx - r, cz - r, cx + r, cz + r], outline="red", width=10)
save(arena, "arena", 1400)
# corridor imagery and heights cut at the mine border, pasted next to the mine layer
half = big.copy()
half[j0:j0 + 512, i0:i0 + 256] = np.asarray(Image.fromarray(lit("mine")).resize((512, 512), Image.BOX))[:, :256]
save(half[j0 - 128:j0 + 640, i0 - 128:i0 + 640], "seam", 1400)


def oblique(eye, look, name, fov=75, size=(1400, 800)):
    """Column-marching render of all layers, finest first."""
    w, h = size
    layers = [(lit(n), data[n][0], meta[n]) for n in ("corridor", "westport", "gorge", "mine")]
    f = w / 2 / np.tan(np.radians(fov) / 2)
    fwd = np.array([look[0] - eye[0], look[2] - eye[2]], float)
    dist = np.linalg.norm(fwd)
    fwd /= dist
    right = np.array([-fwd[1], fwd[0]])
    horizon = h / 2 + (look[1] - eye[1]) / dist * f
    out = np.zeros((h, w, 3), np.uint8)
    out[:] = (150, 185, 225)
    low = np.full(w, h)
    off = (np.arange(w) - w / 2) / f
    t = 8.0
    while t < 26000:
        x = eye[0] + t * (fwd[0] + right[0] * off)
        z = eye[2] + t * (fwd[1] + right[1] * off)
        y = np.zeros(w)
        col = np.full((w, 3), (40, 70, 90), np.uint8)
        for tex, hh, lm in layers:
            res = lm["width"] / hh.shape[1]
            i = np.floor((x - lm["x0"]) / res).astype(int)
            j = np.floor((z - lm["z0"]) / res).astype(int)
            ok = (i >= 0) & (j >= 0) & (i < hh.shape[1]) & (j < hh.shape[0])
            y[ok] = hh[j[ok], i[ok]]
            col[ok] = tex[j[ok], i[ok]]
        top = np.clip(horizon - (y - eye[1]) / t * f, 0, h).astype(int)
        for k in np.nonzero(top < low)[0]:
            out[top[k]:low[k], k] = col[k]
        low = np.minimum(low, top)
        t += max(2.0, t * 0.003)
    save(out, name)


wp = flight["waypoints"]
pos = lambda i: (wp[i]["x"], wp[i]["y"], wp[i]["z"])
oblique((-21900, 500, 11500), (-21800, 0, 8500), "view_westport")
oblique(pos(5), (-2000, 300, 500), "view_coast")
oblique(pos(10), pos(12), "view_climb")
oblique(pos(12), (c["x"], c["height"], c["z"]), "view_ridge")
oblique((c["x"] - 700, c["height"] + 350, c["z"] + 800), (c["x"], c["height"], c["z"]), "view_arena")
print("previews in", PREVIEW)

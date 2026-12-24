"""Shared settings and COG mosaic reading for the terrain bake."""
import json
import os
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.update(
    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    GDAL_HTTP_MULTIPLEX="YES",
    GDAL_HTTP_MAX_RETRY="6",
    GDAL_HTTP_RETRY_DELAY="2",
    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tiff",
    VSI_CACHE="TRUE",
)

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parents[2]
SCRATCH = ROOT / ".scratch" / "linz"
CACHE = SCRATCH / "cache"
PREVIEW = SCRATCH / "preview"
OUT = ROOT / "web" / "data"
for _d in (CACHE, PREVIEW, OUT):
    _d.mkdir(parents=True, exist_ok=True)

E0, N0 = 1505680, 5386464
COLLAR = 128

# name: (x0, z0, width m, depth m, height res m, image res m)
LAYERS = {
    "corridor": (-27728, -6016, 32768, 26624, 8, 4),
    "westport": (-23936, 6656, 4096, 4096, 2, 1),
    "gorge": (-20352, 15616, 4096, 4096, 2, 1),
    "mine": (-2048, -2048, 4096, 4096, 2, 1),
}
# The working north pit: bare benches, coal stockpiles, no lake. See README.
ARENA = (-200, -1808, 1024, 1024)
# The coal plant and its stockpile yard, where the second stage lands.
PLANT = (104, -128, 1024, 1024)

ELEV = ("nz-elevation", "west-coast/west-coast_2020-2022/{}_1m/2193/")
# 0.2m rural imagery covers the entire corridor; 0.075m Buller urban covers Westport and coastal towns.
IMAGERY = "west-coast/west-coast_2024-2026_0.2m/rgb/2193/"
IMAGERY_URBAN = "west-coast/buller_2024-2025_0.075m/rgb/2193/"

# 28 flight-path & haul-road tiles packed into a single 2048x2048x28 WebGPU texture_2d_array:
# (x0, z0, size_m) — indices 0..17 are 2048 m (1.0 m/px) bridging all 4.0 m/px corridor gaps,
# 18..24 are 768 m (0.375 m/px) hero tiles over Gorge, Westport (0.075 m source), and Papahaua Ridge,
# 25..27 are 512 m (0.25 m/px) closing the March Haul Road gap between arena and plant.
FLIGHT_SIZE = 2048
FLIGHT_TILES = [
    (-21120, 14848, 2048),  #  0: Gorge NW exit
    (-21888, 13440, 2048),  #  1: Gorge -> Stop 3
    (-22400, 11840, 2048),  #  2: Stop 3
    (-22656, 10240, 2048),  #  3: Stop 3 -> Westport
    (-20352,  6528, 2048),  #  4: Westport east exit
    (-18752,  6528, 2048),  #  5: Coast Stop 5->6
    (-17152,  6464, 2048),  #  6: Coast Stop 6
    (-15616,  6080, 2048),  #  7: Coast Stop 6->7
    (-14144,  5568, 2048),  #  8: Coast Stop 7 approach
    (-12736,  4928, 2048),  #  9: Coast Stop 7
    (-11392,  4096, 2048),  # 10: Coast Stop 7->8
    (-10048,  3200, 2048),  # 11: Coast Stop 8
    ( -8768,  2240, 2048),  # 12: Coast Stop 8->9
    ( -7488,  1344, 2048),  # 13: Foothills Stop 9
    ( -6144,   576, 2048),  # 14: Foothills Stop 9->10
    ( -4864,  -256, 2048),  # 15: Climb Stop 10->11
    ( -3712,  -704, 2048),  # 16: Climb Stop 11->12
    ( -2688,  -384, 2048),  # 17: Climb Stop 13->Mine
    (-17536, 17984,  768),  # 18: Buller Gorge start (Stops 0-1, 0.375 m/px)
    (-20160, 16064,  768),  # 19: Buller Gorge bend (Stop 2, 0.375 m/px)
    (-22208,  9472,  768),  # 20: Westport town center (0.075 m source -> 0.375 m/px)
    (-21888,  8704,  768),  # 21: Westport river & bridge (0.075 m source -> 0.375 m/px)
    (-21248,  7488,  768),  # 22: Westport river mouth & surf (0.075 m source -> 0.375 m/px)
    ( -1600,  -128,  768),  # 23: Papahaua Ridge crest (Stops 15-16, 0.375 m/px)
    (  -960,  -640,  768),  # 24: Ridge drop into North Pit (Stops 17-18, 0.375 m/px)
    (   144,  -960,  512),  # 25: March Haul Road north (0.25 m/px)
    (   336,  -720,  512),  # 26: March Haul Road mid (0.25 m/px)
    (   448,  -480,  512),  # 27: March Haul Road south (0.25 m/px)
]


def url(bucket, key):
    return f"https://{bucket}.s3.ap-southeast-2.amazonaws.com/{key}"


def list_tiffs(bucket, prefix):
    cache = CACHE / ("list_" + prefix.replace("/", "_") + ".json")
    if cache.exists():
        return json.loads(cache.read_text())
    keys, token = [], None
    while True:
        u = url(bucket, f"?list-type=2&prefix={prefix}")
        if token:
            u += "&continuation-token=" + urllib.parse.quote(token)
        s = urllib.request.urlopen(u).read().decode()
        keys += re.findall(r"<Key>([^<]+\.tiff)</Key>", s)
        m = re.search(r"<NextContinuationToken>([^<]+)<", s)
        if not m:
            break
        token = m[1]
    cache.write_text(json.dumps(keys))
    return keys


def bounds_index(bucket, prefix):
    """{url: (left, bottom, right, top)} for every sheet of a dataset near the corridor."""
    cache = CACHE / ("bounds_" + prefix.replace("/", "_") + ".json")
    if cache.exists():
        return json.loads(cache.read_text())
    keys = [k for k in list_tiffs(bucket, prefix) if re.search(r"/B[QRS](19|20|21|22)[_.]", k)]

    def one(k):
        u = url(bucket, k)
        with rasterio.open("/vsicurl/" + u) as d:
            return u, [round(v, 2) for v in d.bounds]

    with ThreadPoolExecutor(16) as ex:
        out = dict(ex.map(one, keys))
    cache.write_text(json.dumps(out))
    return out


def mosaic(bucket, prefix, x0, z0, w, d, res, bands):
    """Area-average a dataset onto a world-space grid. Returns (array, valid mask, sheets used)."""
    left, top = E0 + x0, N0 - z0
    nx, ny = round(w / res), round(d / res)
    float_data = bands == 1
    out = np.zeros((bands if float_data else 3, ny, nx), np.float32 if float_data else np.uint8)
    valid = np.zeros((ny, nx), bool)

    def one(item):
        u, (sl, sb, sr, st) = item
        # output pixels whose centres fall inside this sheet
        i0 = max(0, int(np.ceil((sl - left) / res - 0.5)))
        i1 = min(nx, int(np.ceil((sr - left) / res - 0.5)))
        j0 = max(0, int(np.ceil((top - st) / res - 0.5)))
        j1 = min(ny, int(np.ceil((top - sb) / res - 0.5)))
        if i1 <= i0 or j1 <= j0:
            return None
        for attempt in range(5):
            try:
                with rasterio.open("/vsicurl/" + u) as ds:
                    px = ds.res[0]
                    c0 = max(0.0, (left + i0 * res - ds.bounds.left) / px)
                    c1 = min(float(ds.width), (left + i1 * res - ds.bounds.left) / px)
                    r0 = max(0.0, (ds.bounds.top - top + j0 * res) / px)
                    r1 = min(float(ds.height), (ds.bounds.top - top + j1 * res) / px)
                    win = Window(c0, r0, c1 - c0, r1 - r0)
                    if float_data:
                        how = Resampling.average if res > px * 1.05 else Resampling.bilinear
                    else:
                        how = Resampling.average if res >= px * 2.5 else Resampling.lanczos
                    if float_data:
                        a = ds.read(1, window=win, out_shape=(j1 - j0, i1 - i0), resampling=how,
                                    masked=True)
                        return u, i0, i1, j0, j1, a.filled(0)[None], ~np.ma.getmaskarray(a)
                    a = ds.read(window=win, out_shape=(ds.count, j1 - j0, i1 - i0), resampling=how)
                    ok = a[3] > 127 if ds.count > 3 else a[:3].any(0)
                    return u, i0, i1, j0, j1, a[:3], ok
            except rasterio.errors.RasterioError:
                if attempt == 4:
                    raise

    used = []
    with ThreadPoolExecutor(16) as ex:
        for r in ex.map(one, bounds_index(bucket, prefix).items()):
            if r is None:
                continue
            u, i0, i1, j0, j1, a, ok = r
            if not ok.any():
                continue
            used.append(u)
            out[:, j0:j1, i0:i1][:, ok] = a[:, ok]
            valid[j0:j1, i0:i1] |= ok
    return out, valid, used


def has_sheets(bucket, prefix, x0, z0, w, d):
    """True if any sheet of `prefix` intersects world box `(x0, z0, w, d)`."""
    left, right = E0 + x0, E0 + x0 + w
    bottom, top = N0 - z0 - d, N0 - z0
    for sl, sb, sr, st in bounds_index(bucket, prefix).values():
        if sr > left and sl < right and st > bottom and sb < top:
            return True
    return False


def mosaic_best(x0, z0, w, d, res):
    """Fetch 0.2m rural imagery, upgrading with colour-matched 0.075m Buller urban imagery where available."""
    base, ok, used = mosaic("nz-imagery", IMAGERY, x0, z0, w, d, res, 3)
    if res <= 1.05 and has_sheets("nz-imagery", IMAGERY_URBAN, x0, z0, w, d):
        urb, uok, uused = mosaic("nz-imagery", IMAGERY_URBAN, x0, z0, w, d, res, 3)
        if uok.any():
            from scipy import ndimage
            both = ok & uok
            urb_f = urb.astype(np.float32)
            if both.sum() > 2000:
                # Subtle mean/std colour alignment onto the 0.2m mosaic so tile boundaries are invisible.
                for ch in range(3):
                    mb, sb = float(base[ch][both].mean()), float(base[ch][both].std()) + 1e-3
                    mu, su = float(urb_f[ch][both].mean()), float(urb_f[ch][both].std()) + 1e-3
                    gain = np.clip(sb / su, 0.78, 1.18)
                    urb_f[ch] = np.clip((urb_f[ch] - mu) * gain + mb, 0, 255)
            dist = ndimage.distance_transform_edt(uok)
            w_u = np.clip(dist / 24.0, 0.0, 1.0).astype(np.float32)
            w_u = w_u * w_u * (3.0 - 2.0 * w_u)
            w_u = np.where(ok, w_u, uok.astype(np.float32))
            for ch in range(3):
                base[ch] = np.clip(base[ch] * (1.0 - w_u) + urb_f[ch] * w_u + 0.5, 0, 255).astype(np.uint8)
            ok |= uok
            used = used + uused
    return base, ok, used

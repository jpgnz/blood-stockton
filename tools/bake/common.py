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
# the only imagery needed: it covers all land in the corridor
IMAGERY = "west-coast/west-coast_2024-2026_0.2m/rgb/2193/"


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
                    how = Resampling.average if res > px * 1.05 else Resampling.bilinear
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

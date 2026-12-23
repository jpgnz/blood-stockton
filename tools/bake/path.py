"""Propose the flight from the Buller Gorge to the arena and check it against the baked heights."""
import gzip
import heapq
import json

from scipy import ndimage

from common import OUT, np

meta = json.loads((OUT / "terrain.json").read_text())["layers"]


def load(name):
    m = meta[name]
    h = np.frombuffer(gzip.decompress((OUT / m["heights"]["file"]).read_bytes()), "<u2")
    h = h.reshape(m["heights"]["height"], m["heights"]["width"]) * 0.02 - 50
    return h, m["x0"], m["z0"], m["heights"]["metresPerSample"]


LAYERS = [load(n) for n in ("corridor", "westport", "gorge", "mine")]


def ground(x, z):
    """Height from the finest layer covering each point, bilinear."""
    x, z = np.broadcast_arrays(np.asarray(x, float), np.asarray(z, float))
    out = np.zeros(x.shape)
    for h, x0, z0, res in LAYERS:
        i, j = (x - x0) / res - 0.5, (z - z0) / res - 0.5
        inside = (i >= 0) & (j >= 0) & (i <= h.shape[1] - 1) & (j <= h.shape[0] - 1)
        out = np.where(inside, ndimage.map_coordinates(
            h, [j.ravel(), i.ravel()], order=1, mode="nearest").reshape(x.shape), out)
    return out


arena = meta["arena"]["flatCircle"]
TARGETS = [(arena["x"] + r * np.cos(a), arena["z"] + r * np.sin(a))
           for r in (0, 75, 150) for a in np.linspace(0, 2 * np.pi, 12, endpoint=False)]
TARGETS = np.array([(x, ground(x, z) + 5, z) for x, z in TARGETS])


def visible(p):
    """Fraction of truck-height points in the arena's flat circle seen from p."""
    t = np.linspace(0, 1, 800)[1:-1]
    line = p + (TARGETS - p)[:, None, :] * t[None, :, None]
    return float((ground(line[..., 0], line[..., 2]) < line[..., 1]).all(1).mean())


def gully(start, end):
    """Cheapest walk from start to end that keeps to low ground for its surroundings."""
    h, x0, z0, res = LAYERS[0]
    h = h[::2, ::2]
    res *= 2
    relative = h - ndimage.uniform_filter(h, 40)
    cost = 1 + np.clip(relative + 60, 0, None) / 15
    cell = lambda p: (int((p[1] - z0) / res), int((p[0] - x0) / res))
    a, b = cell(start), cell(end)
    best, came, queue = {a: 0}, {}, [(0, a)]
    while queue:
        d, c = heapq.heappop(queue)
        if c == b:
            break
        if d > best[c]:
            continue
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                n = (c[0] + dj, c[1] + di)
                if n == c or not (0 <= n[0] < h.shape[0] and 0 <= n[1] < h.shape[1]):
                    continue
                nd = d + np.hypot(dj, di) * cost[n]
                if nd < best.get(n, 1e18):
                    best[n], came[n] = nd, c
                    heapq.heappush(queue, (nd, n))
    path = [b]
    while path[-1] != a:
        path.append(came[path[-1]])
    return np.array([(x0 + (i + 0.5) * res, z0 + (j + 0.5) * res) for j, i in path[::-1]])


def spline(p, steps=60):
    """Uniform Catmull-Rom through the waypoints."""
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.arange(steps)[:, None] / steps
    out = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2
                  + (3 * b - a - 3 * c + d) * t ** 3)
           for a, b, c, d in zip(q, q[1:], q[2:], q[3:])]
    return np.vstack(out + [p[-1:]])


def main():
    ridge = np.array([-1048.0, 200.0])
    # x, z, height above ground
    coast = [
        (-16570, 18580, 170),  # mouth of the Buller Gorge
        (-17630, 18104, 150),
        (-19700, 16500, 130),
        (-21400, 13200, 120),
        (-21822, 9871, 110),   # Westport town centre
        (-20750, 7750, 110),   # over the river mouth to the beach
        (-15800, 7450, 110),
        (-12000, 6100, 120),
        (-8800, 4000, 120),
        (-5885, 1856, 130),    # Birchfield
    ]
    route = gully((-4300, 1100), (ridge[0] - 300, ridge[1] + 60))
    along = np.r_[0, np.cumsum(np.hypot(*np.diff(route, axis=0).T))]
    climb = [(np.interp(s, along, route[:, 0]), np.interp(s, along, route[:, 1]), a)
             for s, a in zip(along[-1] * np.array([0, 0.3, 0.55, 0.72, 0.86, 1]), (100, 90, 110, 160, 215, 55))]
    over = [(*ridge, 55), (-640, -110, 110), (-200, -560, 150)]
    plan = coast + climb + over
    p = np.array([(x, ground(x, z) + a, z) for x, z, a in plan])
    crest = len(coast) + len(climb)

    # lift waypoints until the curve between them clears the ground too
    for _ in range(100):
        s = spline(p)
        short = 45 - (s[:, 1] - ground(s[:, 0], s[:, 2]))
        if short.max() <= 0:
            break
        k = short.argmax()
        for i in {k // 60, min(k // 60 + 1, len(p) - 1)}:
            p[i, 1] += short[k] * 0.6 + 1
    p = np.round(p)

    s = spline(p, 30)
    seen = [visible(q) for q in s]
    first = next(i for i, v in enumerate(seen) if v > 0)
    clear = s[:, 1] - ground(s[:, 0], s[:, 2])
    at_waypoints = [visible(q) for q in p]
    rows = [{"i": i, "x": int(x), "y": int(y), "z": int(z), "ground": round(float(ground(x, z)), 1),
             "above": round(float(y - ground(x, z)), 1), "arenaVisible": round(v, 2)}
            for i, ((x, y, z), v) in enumerate(zip(p, at_waypoints))]
    result = {
        "space": "world metres, x east, y up, z south; y is camera height",
        "interpolation": "checked with uniform Catmull-Rom",
        "waypoints": rows,
        "ridge": {"x": int(p[crest, 0]), "z": int(p[crest, 2]), "waypoint": crest,
                  "ground": round(float(ground(p[crest, 0], p[crest, 2])), 1),
                  "cameraY": int(p[crest, 1])},
        "arenaFirstVisible": {
            "waypoint": next(i for i, v in enumerate(at_waypoints) if v > 0),
            "splineSegment": round(first / 30, 2),
            "x": int(round(s[first, 0])), "y": int(round(s[first, 1])), "z": int(round(s[first, 2]))},
        "clearance": {"min": round(float(clear.min()), 1), "max": round(float(clear.max()), 1)},
    }
    (OUT / "path.json").write_text(json.dumps(result, indent=1) + "\n")
    for r in rows:
        print(r)
    print({k: result[k] for k in ("ridge", "arenaFirstVisible", "clearance")})


if __name__ == "__main__":
    main()

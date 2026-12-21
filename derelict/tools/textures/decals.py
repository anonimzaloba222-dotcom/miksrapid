"""4096x4096 decal atlas: spray-paint graffiti from our own stroke alphabet, posters,
stains, cracks, floor stains and loose sheets. All names and texts are fictional."""
import json
import numpy as np
from scipy import ndimage
from PIL import Image, ImageDraw, ImageFont
from noise import rng, fbm, smooth, mix, rgb, worley

ATLAS = 4096

# ------------------------------------------------------------------ stroke alphabet
# glyph box: x 0..w, y 0 (baseline) .. 1 (cap). Each stroke is a list of control points.
G = {
    'A': (0.8, [[(0, 0), (.4, 1), (.8, 0)], [(.16, .36), (.66, .4)]]),
    'B': (0.7, [[(.05, 0), (.05, 1), (.5, .97), (.62, .77), (.46, .57), (.08, .52), (.54, .5), (.7, .28), (.52, .03), (.02, 0)]]),
    'C': (0.75, [[(.74, .82), (.5, 1), (.16, .86), (.02, .5), (.14, .14), (.46, 0), (.76, .18)]]),
    'D': (0.75, [[(.08, 0), (.06, 1), (.46, .95), (.74, .62), (.68, .24), (.4, .02), (0, 0)]]),
    'E': (0.65, [[(.66, .96), (.08, 1), (.06, .03), (.66, .02)], [(.08, .52), (.52, .54)]]),
    'F': (0.62, [[(.66, .98), (.08, 1), (.04, 0)], [(.08, .52), (.52, .55)]]),
    'G': (0.8, [[(.74, .84), (.46, 1), (.12, .82), (.02, .46), (.2, .08), (.52, 0), (.76, .2), (.76, .44), (.44, .44)]]),
    'H': (0.72, [[(.05, 1), (.04, 0)], [(.66, 1), (.68, 0)], [(.05, .5), (.67, .54)]]),
    'I': (0.3, [[(.15, 1), (.13, 0)]]),
    'K': (0.7, [[(.06, 1), (.04, 0)], [(.66, 1), (.08, .46), (.7, 0)]]),
    'L': (0.6, [[(.08, 1), (.04, .04), (.62, .02)]]),
    'M': (0.95, [[(0, 0), (.14, 1), (.48, .34), (.8, 1), (.95, 0)]]),
    'N': (0.74, [[(.04, 0), (.08, 1), (.64, .02), (.72, 1)]]),
    'O': (0.78, [[(.42, 1), (.1, .82), (.02, .44), (.16, .08), (.44, 0), (.72, .18), (.78, .58), (.64, .9), (.34, 1.02)]]),
    'P': (0.68, [[(.06, 0), (.06, 1), (.5, .98), (.68, .76), (.52, .52), (.06, .48)]]),
    'R': (0.72, [[(.06, 0), (.06, 1), (.5, .98), (.66, .76), (.5, .54), (.08, .48)], [(.34, .5), (.74, 0)]]),
    'S': (0.68, [[(.66, .86), (.42, 1), (.12, .88), (.1, .64), (.38, .52), (.62, .38), (.64, .14), (.38, 0), (.02, .1)]]),
    'T': (0.7, [[(0, .96), (.72, 1.02)], [(.38, .98), (.34, 0)]]),
    'U': (0.74, [[(.06, 1), (.04, .34), (.18, .04), (.46, .02), (.66, .24), (.7, 1)]]),
    'V': (0.76, [[(0, 1), (.36, 0), (.78, 1)]]),
    'W': (1.05, [[(0, 1), (.24, 0), (.52, .7), (.78, 0), (1.06, 1)]]),
    'X': (0.72, [[(.02, 1), (.7, 0)], [(.72, 1), (0, 0)]]),
    'Y': (0.7, [[(0, 1), (.36, .5), (.72, 1)], [(.36, .5), (.3, 0)]]),
    'Z': (0.7, [[(.04, .98), (.7, 1), (.02, .02), (.72, .02)]]),
    '7': (0.66, [[(.02, .94), (.66, 1), (.24, 0)]]),
    '9': (0.62, [[(.58, .76), (.32, .54), (.08, .7), (.16, .96), (.46, 1), (.6, .76), (.54, .34), (.3, 0)]]),
    '3': (0.62, [[(.06, .9), (.36, 1), (.6, .82), (.46, .58), (.22, .52), (.52, .46), (.62, .22), (.36, 0), (.02, .1)]]),
}


def spline(pts, step):
    """Catmull-Rom through control points, resampled at ~step px."""
    p = np.array(pts, np.float64)
    if len(p) == 2:
        p = np.array([p[0], (p[0] + p[1]) / 2, p[1]])
    ext = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(ext) - 2):
        a, b, c, d = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        n = max(2, int(np.linalg.norm(c - b) / step) + 1)
        t = np.linspace(0, 1, n, endpoint=False)[:, None]
        # tension: blend towards straight segments to keep hand-drawn angles
        cr = 0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t ** 3)
        lin = b + (c - b) * t
        out.append(cr * 0.62 + lin * 0.38)
    out.append(p[-1:])
    return np.vstack(out)


def layout(r, word, W, H, margin=0.12, slant=0.18, jitter=0.07, gap=0.1, bounce=0.06):
    """returns list (per letter) of list of strokes in pixel coords fitted into W x H."""
    letters = []
    x = 0
    for ch in word:
        if ch == ' ':
            x += 0.4
            continue
        w, strokes = G[ch]
        rot = r.normal(0, 0.09)
        sc = r.uniform(0.86, 1.14)
        dy = r.normal(0, bounce)
        ls = []
        for s in strokes:
            q = np.array(s, np.float64) + r.normal(0, jitter * 0.5, (len(s), 2))
            q -= [w / 2, .5]
            c, sn = np.cos(rot), np.sin(rot)
            q = q @ np.array([[c, sn], [-sn, c]]) * sc
            q += [w / 2 + x, .5 + dy]
            q[:, 0] += (q[:, 1] - .5) * slant
            ls.append(q)
        letters.append(ls)
        x += w * sc + gap
    allp = np.vstack([s for l in letters for s in l])
    mn, mx = allp.min(0), allp.max(0)
    sx = W * (1 - 2 * margin) / (mx[0] - mn[0])
    sy = H * (1 - 2 * margin) / (mx[1] - mn[1])
    sx = min(sx, sy * 1.45)
    sy = min(sy, sx * 1.5)
    ox = (W - (mx[0] - mn[0]) * sx) / 2
    oy = (H - (mx[1] - mn[1]) * sy) / 2
    return [[np.stack([ox + (s[:, 0] - mn[0]) * sx, H - oy - (s[:, 1] - mn[1]) * sy], 1) for s in l]
            for l in letters], sy


# ------------------------------------------------------------------ paint layer
class Layer:
    """premultiplied RGBA float canvas."""

    def __init__(self, W, H):
        self.W, self.H = W, H
        self.c = np.zeros((H, W, 3), np.float32)
        self.a = np.zeros((H, W), np.float32)

    def over(self, color, alpha):
        col = np.asarray(color, np.float32)
        al = np.clip(alpha, 0, 1)[..., None]
        self.c = col * al + self.c * (1 - al)
        self.a = al[..., 0] + self.a * (1 - al[..., 0])

    def rgba(self):
        col = self.c / np.maximum(self.a, 1e-4)[..., None]
        return np.dstack([col, self.a])


def add_dot(buf, x, y, rad, val, soft):
    """max-blend an anti-aliased round dot."""
    H, W = buf.shape
    R = int(rad * (1 + soft)) + 2
    x0, y0 = int(x) - R, int(y) - R
    x1, y1 = int(x) + R + 1, int(y) + R + 1
    cx0, cy0, cx1, cy1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if cx0 >= cx1 or cy0 >= cy1:
        return
    yy, xx = np.ogrid[cy0:cy1, cx0:cx1]
    d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2).astype(np.float32)
    e0, e1 = rad * (1 - soft), rad * (1 + soft) + 0.8
    m = np.clip((e1 - d) / (e1 - e0), 0, 1)
    sub = buf[cy0:cy1, cx0:cx1]
    np.maximum(sub, m * m * (3 - 2 * m) * val, out=sub)


def spray(r, shape, paths, width, soft=0.3, overspray=1.0, drips=0.3, opacity=1.0, flare=True):
    """Simulate a spray can moving along paths. Returns alpha mask (H,W)."""
    H, W = shape
    core = np.zeros(shape, np.float32)
    mist_pts = []
    pools = []
    for p in paths:
        q = spline(p, max(1.0, width * 0.12))
        n = len(q)
        if n < 2:
            continue
        t = np.linspace(0, 1, n)
        ph = r.uniform(0, 6.3)
        press = 1 + 0.16 * np.sin(t * r.uniform(5, 11) + ph) + 0.1 * np.sin(t * 29 + ph)
        if flare:
            press *= 1 + 0.42 * np.exp(-t * n / 7.0) - 0.45 * smooth(0.86, 1.0, t)  # blob at start, flick at end
        q = q + r.normal(0, width * 0.018, q.shape)
        for i in range(n):
            add_dot(core, q[i, 0], q[i, 1], width * 0.5 * press[i], 1.0, soft)
        k = int(n * width * 0.5 * overspray)
        idx = r.integers(0, n, k)
        off = r.normal(0, width * 0.55, (k, 2))
        mist_pts.append(q[idx] + off)
        if drips > 0:
            L = np.linalg.norm(np.diff(q, axis=0), axis=1).sum()
            nd = r.poisson(drips * L / (width * 18))
            for _ in range(nd):
                pools.append(q[r.integers(0, n)])
            if r.random() < drips:
                pools.append(q[0])
    for (x, y) in pools:
        y += width * 0.25
        L = r.uniform(1.2, 9) * width * r.random() + width
        w = width * r.uniform(0.07, 0.15) + 0.6
        ys = np.arange(0, L, 1.0)
        wob = np.cumsum(r.normal(0, 0.12, len(ys)))
        for i, dy in enumerate(ys):
            add_dot(core, x + wob[i], y + dy, w * (1 - 0.35 * dy / L), 0.95, 0.25)
        add_dot(core, x + wob[-1], y + L, w * 1.35, 0.97, 0.25)
    mist = np.zeros(shape, np.float32)
    if mist_pts:
        m = np.vstack(mist_pts)
        xi = m[:, 0].astype(int)
        yi = m[:, 1].astype(int)
        ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        np.add.at(mist, (yi[ok], xi[ok]), r.uniform(0.25, 0.85, ok.sum()).astype(np.float32))
    halo = ndimage.gaussian_filter(core, width * 0.33 + 1)
    a = np.maximum(core * 0.97, halo * 0.34 * overspray)
    a = a + np.clip(ndimage.gaussian_filter(mist, 0.6) * 1.1, 0, 0.8) * (1 - a)
    return np.clip(a, 0, 1) * opacity


def surface_wear(r, lay, strength=1.0, age=0.0):
    """paint takes the wall texture: pinholes, patchiness, fading, chips."""
    H, W = lay.a.shape
    S = 1 << int(np.ceil(np.log2(max(H, W))))
    n1 = fbm(r, 1.7, 3, shape=(S, S))[:H, :W]
    n2 = fbm(r, 0.6, 40, shape=(S, S))[:H, :W]
    n3 = fbm(r, 1.5, 12, shape=(S, S))[:H, :W]
    f = 1 - strength * (0.14 * smooth(0.45, 0.8, n1) + 0.3 * smooth(0.68, 0.9, n2))
    f *= 1 - age * (0.35 + 0.35 * smooth(0.3, 0.8, n1))
    f *= 1 - smooth(0.79, 0.84, n3 * 0.8 + n2 * 0.2) * min(1, 0.45 + age) * strength
    lay.a *= f
    lay.c *= f[..., None]
    lay.c *= (1 + (n1 - 0.5) * 0.22 + (n2 - 0.5) * 0.12)[..., None]
    np.clip(lay.c, 0, None, out=lay.c)
    lay.c = np.minimum(lay.c, lay.a[..., None])


def edge_fade(a, m=10):
    H, W = a.shape
    x = np.minimum(np.arange(W), np.arange(W)[::-1])
    y = np.minimum(np.arange(H), np.arange(H)[::-1])
    return a * smooth(1, m, x[None, :].astype(np.float32)) * smooth(1, m, y[:, None].astype(np.float32))


# ------------------------------------------------------------------ tags
def flourishes(r, letters, H, size):
    out = []
    first, last = letters[0][0], letters[-1][-1]
    allp = np.vstack([s for l in letters for s in l])
    mn, mx = allp.min(0), allp.max(0)
    kind = r.integers(3)
    if kind == 0:  # underline swoosh with return
        y = mx[1] + size * 0.14
        out.append([(mn[0] + size * 0.1, y - size * 0.05), ((mn[0] + mx[0]) / 2, y + size * 0.09),
                    (mx[0] + size * 0.1, y - size * 0.12), (mx[0] - size * 0.25, y + size * 0.03),
                    ((mn[0] + mx[0]) / 2, y + size * 0.16)])
    elif kind == 1:  # arrow from last letter
        e = last[-1]
        tip = np.array([mx[0] + size * 0.3, mn[1] + size * 0.2])
        out.append([e, (e[0] + size * 0.25, e[1] + size * 0.02), tip])
        out.append([tip + [-size * 0.2, 0], tip, tip + [0, size * 0.2]])
    else:  # crown / halo above
        cx, y = first[0][0] + size * 0.3, mn[1] - size * 0.06
        out.append([(cx - size * .28, y - size * .2), (cx - size * .2, y), (cx + size * .22, y - size * .02),
                    (cx + size * .3, y - size * .24), (cx + size * .1, y - size * .1), (cx, y - size * .26),
                    (cx - size * .1, y - size * .1), (cx - size * .28, y - size * .2)])
    if r.random() < 0.6:  # entry flick
        s = first[0]
        out.append([(s[0] - size * 0.22, s[1] + size * 0.12), (s[0] - size * 0.08, s[1] - size * 0.01), tuple(s)])
    return out


def small_text(r, lay, word, x, y, h, color, width):
    letters, _ = layout(r, word, int(h * 0.75 * len(word) + h), int(h * 1.5), margin=0.14, slant=0.2, gap=0.16)
    paths = [s + [x, y] for l in letters for s in l]
    lay.over(color, spray(r, lay.a.shape, paths, width, overspray=0.5, drips=0.08))


def tag(name, W, H, word, color, seed_extra=0, width_k=0.075, under=None, extra=None, age=0.0, shadow=None):
    r = rng(name, seed_extra)
    lay = Layer(W, H)
    if under:  # older faded tag underneath
        uw, ucol = under
        u, sz = layout(r, uw, W, H, margin=0.08, slant=-0.1, jitter=0.1)
        lay.over(ucol, spray(r, (H, W), [s for l in u for s in l], sz * 0.05, drips=0.15, opacity=0.6))
        surface_wear(r, lay, 1.2, 0.25)
    letters, size = layout(r, word, W, int(H * 0.86), margin=0.17, slant=r.uniform(0.12, 0.4), gap=0.02,
                           jitter=0.11, bounce=0.07)
    letters = [[s + [0, H * 0.1] for s in l] for l in letters]
    paths = [s for l in letters for s in l]
    paths += flourishes(r, letters, H, size)
    w = size * width_k
    if shadow is not None:
        lay.over(shadow, spray(r, (H, W), [np.asarray(p) + [w * 0.8, w * 0.7] for p in paths], w * 1.1, drips=0))
    top = Layer(W, H)
    top.over(color, spray(r, (H, W), paths, w, drips=0.55))
    if extra:
        small_text(r, top, extra, W * 0.58, H * 0.7, H * 0.16, color, w * 0.42)
    surface_wear(r, top, 0.9, age)
    lay.c = top.c + lay.c * (1 - top.a[..., None])
    lay.a = top.a + lay.a * (1 - top.a)
    return lay


# ------------------------------------------------------------------ bubble throw-ups
def disk(rad):
    R = int(np.ceil(rad))
    y, x = np.ogrid[-R:R + 1, -R:R + 1]
    return x * x + y * y <= rad * rad


def stroke_mask(shape, paths, width):
    im = Image.new('L', (shape[1], shape[0]), 0)
    d = ImageDraw.Draw(im)
    for p in paths:
        q = spline(p, 2.5)
        for v in q:
            d.ellipse([v[0] - width / 2, v[1] - width / 2, v[0] + width / 2, v[1] + width / 2], fill=255)
    return np.asarray(im) > 127


def wobble(r, m, amp):
    H, W = m.shape
    S = 1 << int(np.ceil(np.log2(max(H, W))))
    dx = (fbm(r, 2.2, 4, shape=(S, S))[:H, :W] - 0.5) * amp
    dy = (fbm(r, 2.2, 4, shape=(S, S))[:H, :W] - 0.5) * amp
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    return ndimage.map_coordinates(m.astype(np.float32), [y + dy, x + dx], order=1)


def dil(m, rad):
    """fast round dilation via distance transform; returns soft float mask."""
    d = ndimage.distance_transform_edt(m < 0.5)
    return np.clip(rad - d + 0.5, 0, 1).astype(np.float32)


def throwup(name, W, H, word, fill1, fill2, outline, shade, bg_tags=(), age=0.0):
    r = rng(name)
    lay = Layer(W, H)
    for i, (w_, col) in enumerate(bg_tags):  # tags that were there first
        ww, hh = int(W * r.uniform(0.4, 0.6)), int(H * r.uniform(0.32, 0.45))
        ls, sz = layout(r, w_, ww, hh, margin=0.08, slant=0.25)
        ox, oy = (r.uniform(0, 0.15) * W if i % 2 == 0 else W - ww - r.uniform(0, 0.1) * W), r.uniform(0, H - hh)
        lay.over(col, spray(r, (H, W), [s + [ox, oy] for l in ls for s in l], sz * 0.06, opacity=0.75))
    surface_wear(r, lay, 1.0, 0.2)
    top = Layer(W, H)
    letters, size = layout(r, word, W, H, margin=0.17, slant=r.uniform(0.0, 0.16), gap=-0.02 + 0.06, jitter=0.03,
                           bounce=0.045)
    lw = size * 0.29
    ow = max(4.0, size * 0.026)
    depth = size * 0.085
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ramp = smooth(H * 0.3, H * 0.72, yy + (fbm(r, 2.0, 4, shape=(2048, 2048))[:H, :W] - 0.5) * H * 0.18)
    fill = mix(np.broadcast_to(rgb(*fill1), (H, W, 3)), rgb(*fill2), ramp)
    streak = fbm(r, 1.2, 4, shape=(2048, 2048), aniso=(5, 1))[:H, :W]
    patch = fbm(r, 1.8, 6, shape=(2048, 2048))[:H, :W]
    for l in letters:
        m = wobble(r, stroke_mask((H, W), l, lw), size * 0.035) > 0.5
        outer = dil(m, ow)
        # 3D extrusion down-right
        ex = np.zeros((H, W), np.float32)
        for k in range(1, 9):
            s = depth * k / 8
            ex = np.maximum(ex, ndimage.shift(outer, (s * 0.85, s * 0.6), order=1))
        exo = dil(ex > 0.5, ow * 0.7)
        top.over(rgb(*outline), ndimage.gaussian_filter(exo, 0.7))
        top.over(rgb(*shade), ndimage.gaussian_filter(ex, 0.8))
        top.over(rgb(*outline), ndimage.gaussian_filter(outer, 0.9))
        fm = ndimage.gaussian_filter(m.astype(np.float32), 1.0)
        top.over(fill * (1 + (streak - 0.5) * 0.3)[..., None], fm * (0.86 + 0.14 * smooth(0.25, 0.6, patch)))
        # inner shading + highlights drawn as quick spray strokes
        inner = ndimage.binary_erosion(m, disk(ow * 1.6))
        rim = m & ~inner & ~ndimage.shift(m, (-ow * 1.4, -ow * 0.8), order=0)
        hl = []
        for s in l:
            q = spline(s, 3)
            n = len(q)
            if n > 8 and r.random() < 0.8:
                i0 = int(r.uniform(0.05, 0.5) * n)
                i1 = i0 + max(4, int(n * r.uniform(0.12, 0.25)))
                hl.append(q[i0:i1:3] + [-lw * 0.2, -lw * 0.22])
        if hl:
            h = spray(r, (H, W), hl, max(5, ow * 1.7), overspray=0.25, drips=0)
            top.over(rgb(244, 242, 232), h * inner)
        top.over(rgb(*shade), ndimage.gaussian_filter(rim.astype(np.float32), 1.2) * 0.45)
        # soft overspray around the letter
        halo = ndimage.gaussian_filter(outer, ow * 1.5) * (1 - outer)
        top.over(rgb(*outline), halo * 0.3 * (r.random((H, W)) < 0.6))
    # drips from the outline bottom
    pa = []
    for l in letters:
        for s in l:
            q = spline(s, 4)
            low = q[np.argmax(q[:, 1])]
            if r.random() < 0.6:
                x = low[0] + r.uniform(-lw * 0.3, lw * 0.3)
                y = low[1] + lw * 0.45
                pa.append((x, y))
    d = np.zeros((H, W), np.float32)
    for x, y in pa:
        L = r.uniform(0.05, 0.22) * size
        for t in np.arange(0, L, 1.0):
            add_dot(d, x + np.sin(t * 0.05) * 0.8, y + t, ow * 0.42 * (1 - 0.3 * t / L), 1, 0.25)
        add_dot(d, x + np.sin(L * 0.05) * 0.8, y + L, ow * 0.6, 1, 0.25)
    top.over(rgb(*outline), d)
    surface_wear(r, top, 0.8, age)
    lay.c = top.c + lay.c * (1 - top.a[..., None])
    lay.a = top.a + lay.a * (1 - top.a)
    return lay


# ------------------------------------------------------------------ pieces
def poly_stroke(r, pts, w):
    """angular ribbon polygon along a polyline with tapering, sheared ends (wildstyle bars)."""
    q = np.asarray(pts, np.float64)
    if len(q) > 3:
        q = spline(q, w * 0.9)
    d = np.gradient(q, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    t = np.linspace(0, 1, len(q))[:, None]
    wt = w * (0.82 + 0.36 * np.abs(t - r.uniform(0.3, 0.7)) * 2)
    left = q + nrm * wt / 2
    right = q - nrm * wt / 2
    left[0] -= d[0] * w * r.uniform(0.1, 0.55)
    right[-1] += d[-1] * w * r.uniform(0.1, 0.55)
    return [tuple(v) for v in left] + [tuple(v) for v in right[::-1]]


def arrow(tip, d, s):
    d = d / np.linalg.norm(d)
    n = np.array([-d[1], d[0]])
    return [tuple(tip + d * s), tuple(tip + n * s * 0.75 - d * s * 0.15), tuple(tip + n * s * 0.22),
            tuple(tip - n * s * 0.22), tuple(tip - n * s * 0.75 - d * s * 0.15)]


def piece(name, W, H, word, cols, bg, outline, key, under_tags, age=0.0):
    r = rng(name)
    S = (2048, 2048)
    lay = Layer(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # background cloud: clusters of fat spray circles
    cloud = np.zeros((H, W), np.float32)
    for _ in range(46):
        cx = r.uniform(0.12, 0.88) * W
        cy = H * 0.52 + r.normal(0, H * 0.09) + np.sin(cx / W * 9) * H * 0.04
        add_dot(cloud, cx, cy, r.uniform(0.11, 0.22) * H, 1, 0.12)
    n = fbm(r, 1.6, 5, shape=S)[:H, :W]
    lay.over(rgb(*bg), cloud * (0.7 + 0.3 * n))
    lay.over(rgb(*bg), np.clip(ndimage.gaussian_filter(cloud, 22) - cloud, 0, 1) * 0.6 * (r.random((H, W)) < 0.55))
    letters, size = layout(r, word, W, H, margin=0.19, slant=0.12, gap=-0.02, jitter=0.04, bounce=0.05)
    lw = size * 0.19
    ow = max(4.0, size * 0.022)
    masks = []
    for li, l in enumerate(letters):
        im = Image.new('L', (W, H), 0)
        dr = ImageDraw.Draw(im)
        for s in l:
            s = s.copy()
            # exaggerate stroke ends
            a0 = s[0] - s[1]
            s[0] = s[0] + a0 / (np.linalg.norm(a0) + 1e-9) * lw * r.uniform(0.0, 0.5)
            dr.polygon(poly_stroke(r, s, lw * r.uniform(0.85, 1.2)), fill=255)
        ends = [s for s in l]
        for _ in range(2 if li in (0, len(letters) - 1) else 1):
            s = ends[r.integers(len(ends))]
            a, b = (s[0], s[1]) if r.random() < 0.5 else (s[-1], s[-2])
            d = a - b
            d = d / np.linalg.norm(d)
            side = -1 if li == 0 else 1
            mid = a + d * lw * 0.8 + np.array([side * lw * r.uniform(0.2, 0.9), 0])
            tip = mid + np.array([side * lw * r.uniform(0.6, 1.3), r.uniform(-0.8, 0.8) * lw])
            tip = np.clip(tip, [lw, lw], [W - lw, H - lw])
            dr.polygon(poly_stroke(r, [a, mid, tip], lw * 0.34), fill=255)
            dr.polygon(arrow(tip, tip - mid, lw * 0.42), fill=255)
        masks.append(wobble(r, np.asarray(im) > 127, size * 0.008) > 0.5)
    allm = np.any(masks, axis=0)
    # key line + 3D block around the whole word
    outer = dil(allm, ow)
    ex = np.zeros((H, W), np.float32)
    depth = size * 0.11
    for k in range(1, 11):
        s = depth * k / 10
        ex = np.maximum(ex, ndimage.shift(outer, (s * 0.8, -s * 0.65), order=1))
    lay.over(rgb(*key), dil(ex > 0.5, ow * 2.2))
    lay.over(rgb(*outline), dil(ex > 0.5, ow * 0.8))
    side = mix(np.broadcast_to(rgb(*cols[2]) * 0.55, (H, W, 3)), rgb(*outline), smooth(H * 0.45, H * 0.85, yy))
    lay.over(side, ex)
    lay.over(rgb(*key), dil(allm, ow * 2.4) * (1 - ex))
    # fill gradient shared by all letters, with geometric cuts and bubbles
    g = smooth(H * 0.24, H * 0.76, yy + (n - 0.5) * H * 0.14 + np.sin(xx / W * 22) * H * 0.035)
    fill = mix(np.broadcast_to(rgb(*cols[0]), (H, W, 3)), rgb(*cols[1]), smooth(0.15, 0.6, g))
    fill = mix(fill, rgb(*cols[2]), smooth(0.55, 0.95, g))
    deco = Image.new('L', (W, H), 0)
    dd = ImageDraw.Draw(deco)
    for _ in range(14):
        cx, cy = r.uniform(0.2, 0.8) * W, r.uniform(0.45, 0.7) * H
        pts = [(cx, cy), (cx + r.uniform(30, 120), cy - r.uniform(10, 90)), (cx + r.uniform(40, 160), cy - r.uniform(0, 40))]
        dd.polygon(pts, fill=120)
    for _ in range(40):
        cx, cy, rad = r.uniform(0.15, 0.85) * W, r.uniform(0.3, 0.75) * H, r.uniform(4, 0.035 * H)
        dd.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=255, width=max(2, int(rad * 0.25)))
    deco = np.asarray(deco).astype(np.float32) / 255
    fill = mix(fill, fill * 0.55 + 0.45, smooth(0.6, 0.9, deco))
    fill = mix(fill, fill * 0.62, smooth(0.2, 0.45, deco) * (1 - smooth(0.6, 0.7, deco)))
    streak = fbm(r, 1.2, 6, shape=S, aniso=(1, 4))[:H, :W]
    fill = fill * (1 + (streak - 0.5) * 0.18)[..., None]
    for m in masks:
        lay.over(rgb(*outline), ndimage.gaussian_filter(dil(m, ow), 0.8))
        fm = ndimage.gaussian_filter(m.astype(np.float32), 0.9)
        lay.over(fill, fm * (0.92 + 0.08 * smooth(0.2, 0.6, n)))
        inline = m & ~ndimage.binary_erosion(m, disk(ow * 1.15))
        top_edge = inline & ~ndimage.shift(m, (ow * 1.6, ow * 0.9), order=0)
        lay.over(rgb(250, 248, 236), ndimage.gaussian_filter(top_edge.astype(np.float32), 0.9) * 0.85)
    # sparkle stars and highlight dabs
    for _ in range(6):
        ys, xs = np.nonzero(allm)
        i = r.integers(len(ys))
        x, y, s = float(xs[i]), float(ys[i]), r.uniform(0.04, 0.09) * size
        paths = [[(x - s, y), (x, y), (x + s, y)], [(x, y - s * 1.3), (x, y), (x, y + s * 1.3)]]
        h = spray(r, (H, W), paths, max(2.5, ow * 0.55), overspray=0.2, drips=0, flare=False)
        add_dot(h, x, y, s * 0.3, 1.0, 0.95)
        lay.over(rgb(255, 253, 240), h)
    # crew signature and dedication
    small_text(r, lay, under_tags[0][0], W * 0.02, H * 0.74, H * 0.15, rgb(*under_tags[0][1]), ow * 1.1)
    small_text(r, lay, '97' if False else '79', W * 0.83, H * 0.77, H * 0.12, rgb(*key), ow)
    surface_wear(r, lay, 0.75, age)
    # later tags sprayed on top by other writers
    for w_, col in under_tags[1:]:
        ww, hh = int(W * 0.24), int(H * 0.34)
        ls, sz = layout(r, w_, ww, hh, margin=0.08, slant=0.3)
        ox, oy = r.uniform(0.05, 0.72) * W, r.uniform(0.42, 0.62) * H
        lay.over(rgb(*col), spray(r, (H, W), [s + [ox, oy] for l in ls for s in l], sz * 0.06, drips=0.5))
    return lay


# ------------------------------------------------------------------ printed matter
FONTS = {'sb': '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
         's': '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
         'rb': '/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf',
         'r': '/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf',
         'm': '/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf'}


def font(k, s):
    try:
        return ImageFont.truetype(FONTS[k], int(s))
    except OSError:
        return ImageFont.load_default(int(s))


def fit_text(d, x, y, w, text, k, size, fill, center=True):
    f = font(k, size)
    while d.textlength(text, font=f) > w and size > 6:
        size -= 2
        f = font(k, size)
    tx = x + (w - d.textlength(text, font=f)) / 2 if center else x
    d.text((tx, y), text, font=f, fill=fill)
    return y + size * 1.08


WORDS = ('the council said on monday that residents of the old quarter would be moved before winter while '
         'works continue along the canal and several owners dispute the order a spokesman declined to comment '
         'on the fire at the mill but neighbours report lights at night prices of bread and fuel rose again '
         'harbour union votes to continue the strike rain expected later this week').split()


def columns(r, d, box, ncol, size, fill):
    x0, y0, x1, y1 = box
    cw = (x1 - x0) / ncol
    f = font('r', size)
    for c in range(ncol):
        y = y0
        while y < y1 - size:
            line = ''
            while d.textlength(line, font=f) < cw - 16:
                line += WORDS[r.integers(len(WORDS))] + ' '
            line = line.rsplit(' ', 2)[0]
            if r.random() < 0.08:
                line = line[:len(line) // 2] + '.'
                y += size * 0.5
            d.text((x0 + c * cw + 4, y), line, font=f, fill=fill)
            y += size * 1.12


def weather_paper(r, im, tears=1.0, stain=1.0, holes=True):
    """torn edges, folds, water stains, fading. returns RGBA float."""
    W, H = im.size
    a = np.asarray(im.convert('RGB')).astype(np.float32) / 255
    S = 1024
    nz = lambda slope, lo: fbm(r, slope, lo, shape=(S, S))[:H, :W]
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    e = np.minimum(np.minimum(x, W - 1 - x), np.minimum(y, H - 1 - y))
    ragged = e - 5 - (nz(1.8, 6) - 0.5) * 34 * tears - (nz(1.0, 50) - 0.5) * 10
    alpha = smooth(-0.5, 1.0, ragged)
    bites = np.zeros((H, W), np.float32)
    for _ in range(int(2 * tears) + 1):
        cx = r.choice([0, W]) if r.random() < 0.7 else r.uniform(0, W)
        cy = r.uniform(0, H) if cx in (0, W) else r.choice([0, H])
        d = np.hypot(x - cx, y - cy) + (nz(1.7, 5) - 0.5) * 90 + (nz(1.0, 40) - 0.5) * 20
        bites = np.maximum(bites, 1 - smooth(-1, 1, d - r.uniform(0.05, 0.17) * min(W, H) * tears))
    if holes:
        h = nz(1.9, 4) * 0.8 + nz(1.2, 20) * 0.2
        bites = np.maximum(bites, smooth(0.93, 0.94, h) * min(1, tears))
    alpha *= 1 - bites
    torn_edge = np.clip(ndimage.gaussian_filter(1 - alpha, 3) * 2.4, 0, 1) * alpha
    a = mix(a, rgb(206, 196, 172), torn_edge * 0.75)
    lum = (a @ np.array([0.3, 0.6, 0.1], np.float32))[..., None]
    a = mix(a, lum, 0.25)
    a = a * 0.86 + 0.05
    a = mix(a, a * rgb(228, 202, 150), smooth(0.2, 0.9, nz(2.0, 2)) * 0.75)
    n = nz(2.2, 2) * 0.85 + nz(1.3, 20) * 0.15
    m = smooth(0.62, 0.68, n)
    rim = smooth(0.62, 0.635, n) * (1 - smooth(0.645, 0.68, n))
    a = mix(a, a * rgb(196, 164, 116), m * 0.45 * stain)
    a = mix(a, a * rgb(160, 126, 88), rim * 0.7 * stain)
    # crumple shading
    hgt = nz(2.4, 3) * 40 + np.abs(nz(2.0, 6) - 0.5) * 24
    for fx in (W / 2 + r.uniform(-20, 20),):
        hgt += np.abs(x - fx) * -0.08 * (np.abs(x - fx) < 40)
    sh = np.clip(1 + (np.gradient(hgt, axis=1) * -0.6 + np.gradient(hgt, axis=0) * -0.9) * 0.16, 0.72, 1.18)
    a *= sh[..., None]
    fold = np.exp(-((y - H / 2 - (nz(2.0, 4) - 0.5) * 8) / 1.6) ** 2)
    a = mix(a, rgb(222, 214, 190), fold * 0.45)
    a = mix(a, a * rgb(132, 114, 92), smooth(0.55, 0.92, nz(1.8, 4)) * 0.55)
    a *= (1 + (nz(0.5, 80) - 0.5) * 0.16)[..., None]
    return np.dstack([np.clip(a, 0, 1), edge_fade(alpha, 4)])


def poster(name, W, H, kind):
    r = rng(name)
    paper = [(214, 205, 180), (198, 70, 52), (226, 190, 70), (210, 208, 198), (44, 62, 96)][kind]
    ink = [(30, 26, 24), (240, 228, 200), (32, 26, 30), (34, 30, 28), (222, 214, 190)][kind]
    im = Image.new('RGB', (W, H), paper)
    d = ImageDraw.Draw(im)
    m, w = 24, W - 48
    if kind == 0:
        d.rectangle([m - 8, m - 8, W - m + 8, H - m + 8], outline=ink, width=5)
        y = fit_text(d, m, 36, w, 'NOTICE', 'sb', 92, (150, 34, 28))
        y = fit_text(d, m, y, w, 'DANGEROUS STRUCTURE', 'sb', 40, ink)
        d.line([m + 10, y + 8, W - m - 10, y + 8], fill=ink, width=4)
        y = fit_text(d, m, y + 24, w, 'NO ENTRY BY ORDER OF THE', 'sb', 28, ink)
        y = fit_text(d, m, y, w, 'HALVERN DISTRICT SURVEYOR', 'sb', 28, ink)
        columns(r, d, (m + 6, y + 18, W - m - 6, H - 100), 1, 19, ink)
        fit_text(d, m, H - 80, w, 'Ref. HV/0427-B   Do not remove', 'm', 20, ink)
    elif kind == 1:
        y = fit_text(d, m, 30, w, 'SAT 17 MAY', 'sb', 44, ink)
        y = fit_text(d, m, y, w, 'BASEMENT', 'sb', 100, (28, 20, 20))
        y = fit_text(d, m, y, w, 'STATIC', 'sb', 128, ink)
        for k in range(9):
            rr = 118 - k * 13
            d.ellipse([W / 2 - rr, y + 130 - rr, W / 2 + rr, y + 130 + rr], outline=(28, 20, 20) if k % 2 else ink, width=6)
        y += 270
        y = fit_text(d, m, y, w, 'MOTH CIRCUIT + THE PALE OXEN', 'sb', 28, ink)
        fit_text(d, m, y + 6, w, 'pay what you can / bring a torch', 'm', 22, ink)
    elif kind == 2:
        y = fit_text(d, m, 30, w, 'HOUSING IS', 'sb', 74, ink)
        y = fit_text(d, m, y, w, 'NOT A LUXURY', 'sb', 74, ink)
        d.polygon([(W / 2, y + 20), (W - 90, y + 130), (W - 130, y + 130), (W - 130, y + 250), (130, y + 250),
                   (130, y + 130), (90, y + 130)], fill=ink)
        d.rectangle([W / 2 - 30, y + 170, W / 2 + 30, y + 250], fill=paper)
        y = fit_text(d, m, y + 275, w, 'TENANTS MEETING', 'sb', 46, (150, 34, 28))
        y = fit_text(d, m, y, w, 'Thursdays 7pm, the Copper Yard', 'rb', 26, ink)
        fit_text(d, m, y, w, 'soup provided', 'r', 24, ink)
    elif kind == 3:
        y = fit_text(d, m, 30, w, 'MISSING CAT', 'sb', 70, ink)
        d.rectangle([60, y + 14, W - 60, y + 270], fill=(150, 146, 136))
        cx, cy = W / 2, y + 160
        d.ellipse([cx - 80, cy - 70, cx + 80, cy + 75], fill=(52, 46, 42))
        d.polygon([(cx - 76, cy - 30), (cx - 70, cy - 118), (cx - 20, cy - 66)], fill=(52, 46, 42))
        d.polygon([(cx + 76, cy - 30), (cx + 70, cy - 118), (cx + 20, cy - 66)], fill=(52, 46, 42))
        for sx in (-34, 34):
            d.ellipse([cx + sx - 14, cy - 22, cx + sx + 14, cy - 2], fill=(206, 184, 92))
            d.ellipse([cx + sx - 4, cy - 22, cx + sx + 4, cy - 2], fill=(20, 18, 16))
        y = fit_text(d, m, y + 290, w, '"BISCUIT"  grey, very shy', 'rb', 32, ink)
        columns(r, d, (m + 10, y + 10, W - m - 10, H - 110), 1, 19, ink)
        for i in range(7):
            x = m + i * w / 7
            d.line([x, H - 96, x, H - 10], fill=ink, width=2)
            t = Image.new('L', (90, 30), 0)
            ImageDraw.Draw(t).text((2, 4), '0553 0182', font=font('m', 15), fill=255)
            t = t.rotate(90, expand=True)
            im.paste(ink, (int(x + 12), H - 100), t)
    else:
        y = fit_text(d, m, 40, w, 'THE GLASSWORKS', 'rb', 48, ink)
        y = fit_text(d, m, y, w, 'REDEVELOPMENT', 'sb', 42, (206, 160, 70))
        base = y + 330
        for i, (bx, bw, bh) in enumerate([(50, 80, 190), (140, 70, 290), (220, 100, 230), (330, 60, 150)]):
            d.rectangle([bx, base - bh, bx + bw, base], fill=(150, 158, 170))
            for wy in range(int(base - bh + 14), int(base - 16), 30):
                for wx in range(bx + 10, bx + bw - 16, 22):
                    d.rectangle([wx, wy, wx + 10, wy + 16], fill=paper)
        y = fit_text(d, m, base + 24, w, '48 luxury lofts - coming soon', 'r', 28, ink)
        fit_text(d, m, y + 8, w, 'Vantrel & Rowe Holdings', 'rb', 24, ink)
        col = (188, 40, 30)
        lr = Layer(W, H)
        small_text(r, lr, 'NO', W * 0.18, H * 0.3, 190, rgb(*col), 17)
        ov = lr.rgba()
        base_a = np.asarray(im).astype(np.float32) / 255
        im = Image.fromarray((mix(base_a, ov[..., :3], ov[..., 3]) * 255).astype(np.uint8))
    return weather_paper(r, im, tears=r.uniform(0.5, 0.95), stain=0.7)


def sheet(name, W, H, kind):
    r = rng(name)
    paper = [(198, 192, 172), (204, 196, 170), (224, 206, 110), (214, 214, 206)][kind]
    ink = (40, 36, 34)
    im = Image.new('RGB', (W, H), paper)
    d = ImageDraw.Draw(im)
    if kind in (0, 1):
        title, head = [('The Halvern Courier', 'MILL QUARTER TO BE CLEARED'),
                       ('EVENING LEDGER', 'STRIKE ENTERS SIXTH WEEK')][kind]
        y = fit_text(d, 14, 12, W - 28, title, 'rb', 46, ink)
        d.line([14, y + 2, W - 14, y + 2], fill=ink, width=3)
        d.text((16, y + 6), 'Tuesday 4 March      Late edition      35p', font=font('r', 13), fill=ink)
        d.line([14, y + 24, W - 14, y + 24], fill=ink, width=1)
        y = fit_text(d, 14, y + 30, W - 28, head, 'sb', 40, ink)
        ph = (np.clip(fbm(r, 1.9, 2, shape=(256, 256))[:150, :230] * 1.2, 0, 1) * 150 + 40).astype(np.uint8)
        pim = Image.fromarray(ph, 'L').convert('RGB')
        pd = ImageDraw.Draw(pim)
        for i in range(5):
            bx = 8 + i * 44
            bh = int(r.uniform(50, 110))
            pd.rectangle([bx, 150 - bh, bx + 36, 150], fill=(44, 44, 44))
            for wy in range(150 - bh + 8, 140, 20):
                pd.rectangle([bx + 7, wy, bx + 14, wy + 10], fill=(140, 140, 140))
                pd.rectangle([bx + 21, wy, bx + 28, wy + 10], fill=(140, 140, 140))
        im.paste(pim, (16, int(y + 8)))
        columns(r, d, (250, y + 8, W - 10, y + 160), 1, 12, ink)
        columns(r, d, (12, y + 170, W - 10, H - 12), 3, 12, ink)
    elif kind == 2:
        y = fit_text(d, 20, 30, W - 40, 'CASH 4 SCRAP', 'sb', 62, ink)
        y = fit_text(d, 20, y, W - 40, 'copper - lead - brass', 'rb', 34, ink)
        d.ellipse([W / 2 - 90, y + 20, W / 2 + 90, y + 200], outline=(150, 40, 30), width=10)
        fit_text(d, W / 2 - 80, y + 75, 160, 'TOP', 'sb', 50, (150, 40, 30))
        fit_text(d, W / 2 - 80, y + 125, 160, 'PRICES', 'sb', 36, (150, 40, 30))
        columns(r, d, (30, y + 220, W - 30, H - 30), 2, 15, ink)
    else:
        y = fit_text(d, 20, 22, W - 40, 'FINAL REMINDER', 'sb', 36, (150, 40, 30))
        for t in ('Account 00-4471-92', 'Flat 6, 14 Tanner Row', 'Amount due: 218.40'):
            y = fit_text(d, 24, y + 4, W - 48, t, 'm', 20, ink, False)
        columns(r, d, (20, y + 16, W - 20, H - 80), 1, 15, ink)
        fit_text(d, 20, H - 60, W - 40, 'Northgate Water & Power', 'rb', 22, ink)
    return weather_paper(r, im, tears=r.uniform(0.6, 1.0), stain=0.8)


# ------------------------------------------------------------------ stains and cracks
def rgba_of(col, a):
    return np.dstack([np.clip(col, 0, 1), edge_fade(np.clip(a, 0, 1), 24)])


def water_stain(name, W, H, variant):
    r = rng(name)
    S = 1024
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = x / W, y / H
    nz = lambda slope, lo, an=(1, 1): fbm(r, slope, lo, shape=(S, S), aniso=an)[:H, :W]
    base_cols = [rgb(96, 68, 38), rgb(70, 58, 44), rgb(128, 84, 40), rgb(48, 46, 34), rgb(112, 92, 64), rgb(36, 32, 28)]
    col = base_cols[variant % 6]
    edges = smooth(0, 0.14, u) * smooth(0, 0.14, 1 - u)
    if variant in (0, 4):  # tide-marked seep from above
        front = 0.45 + (nz(2.0, 3) - 0.5) * 0.8 + (nz(1.5, 14) - 0.5) * 0.12
        a = smooth(0.0, 0.02, front - v) * (0.22 + 0.25 * nz(1.8, 4))
        for off, k in ((0.0, 0.75), (0.09, 0.45), (0.19, 0.3)):
            a += np.exp(-((front - off - v - 0.012) / 0.012) ** 2) * k
        a *= edges
    elif variant in (1, 3):  # streaks running down
        a = np.zeros((H, W), np.float32)
        for i in range(70):
            cx = r.normal(W / 2, W * 0.18)
            w = r.uniform(2, 20)
            L = r.uniform(0.25, 1.0) * H
            wob = (nz(2.0, 3)[:, int(np.clip(cx, 0, W - 1))] - 0.5) * 30
            prof = np.exp(-((x - cx - wob[:, None]) / w) ** 2)
            a = np.maximum(a, prof * np.clip(1 - y / L, 0, 1) ** 0.7 * r.uniform(0.25, 0.8))
        a += np.exp(-(v / 0.06) ** 2) * 0.6
        a *= edges * (0.6 + 0.6 * nz(1.3, 8, (1, 0.15)))
    elif variant == 2:  # rust bleed from a fixing
        d = np.hypot((u - 0.5) * W, (v - 0.14) * H)
        a = (1 - smooth(8, 18, d + (nz(1.5, 20) - 0.5) * 14))
        width = 10 + 70 * np.clip(v - 0.14, 0, 1)
        a = np.maximum(a, np.exp(-((x - W / 2 - (nz(2.0, 4) - 0.5) * 70) / width) ** 2) * smooth(0.12, 0.16, v)
                       * np.clip(1 - (v - 0.14) / 0.84, 0, 1) * (0.4 + nz(1.2, 8, (1, 0.12))))
        col = mix(np.broadcast_to(col, (H, W, 3)), rgb(66, 38, 24), smooth(0.4, 0.95, a))
    else:  # mould bloom
        d = np.hypot((u - 0.5) * 2, (v - 0.62) * 1.7) + (nz(1.9, 3) - 0.5) * 1.1
        m = 1 - smooth(0.25, 0.95, d)
        f1, _, _ = worley(r, 9000, shape=(S, S))
        dots = (1 - smooth(1.5, 6, f1[:H, :W])) * smooth(0.45, 0.7, nz(1.4, 10))
        a = m * (0.3 + 0.4 * nz(1.6, 6)) + dots * smooth(0.0, 0.7, m + 0.15) * 0.9
    a *= 0.75 + 0.5 * nz(0.8, 40)
    col = np.broadcast_to(col, (H, W, 3)) * (0.75 + 0.5 * nz(1.8, 6))[..., None]
    return rgba_of(col, a * 0.92)


def crack(name, W, H, variant):
    r = rng(name)
    im = Image.new('L', (W * 2, H * 2), 0)
    d = ImageDraw.Draw(im)

    def grow(p, ang, length, width, depth):
        steps = int(length / 9)
        for i in range(steps):
            ang += r.normal(0, 0.38)
            ang += (base_ang - ang) * 0.12 if depth == 0 else 0
            q = p + r.uniform(5, 13) * np.array([np.cos(ang), np.sin(ang)])
            w = width * (1 - i / steps) ** 0.7
            d.line([tuple(p), tuple(q)], fill=255, width=max(1, int(w)))
            if depth < 2 and r.random() < 0.045:
                grow(q, ang + r.choice([-1, 1]) * r.uniform(0.5, 1.3), length * r.uniform(0.15, 0.45), w * 0.6, depth + 1)
            p = q
    S = np.array([W * 2, H * 2], np.float64)
    starts = [((0.08, 0.06), 0.85, 1.0), ((0.5, 0.04), 1.55, 0.95), ((0.5, 0.5), 0.0, 0.5)][variant]
    if variant == 2:
        for k in range(6):
            base_ang = k * 1.05 + r.uniform(-0.3, 0.3)
            grow(S * 0.5, base_ang, W * r.uniform(0.6, 0.95), 11, 0)
    else:
        base_ang = starts[1]
        grow(S * starts[0], base_ang, W * 2.2 * starts[2], 15, 0)
    a = np.asarray(im.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255
    a = np.clip(a * 1.5, 0, 1)
    lip = np.clip(ndimage.shift(a, (2.5, 1.5), order=1) - a, 0, 1)
    halo = np.clip(ndimage.gaussian_filter(a, 6) * 1.6, 0, 1)
    col = mix(np.broadcast_to(rgb(120, 105, 88), (H, W, 3)), rgb(22, 18, 15), a)
    al = np.maximum(a * 0.95, halo * 0.3)
    col = mix(col, rgb(214, 204, 184), smooth(0.1, 0.6, lip))
    return rgba_of(col, np.maximum(al, lip * 0.55))


def floor_stain(name, W, H, variant):
    r = rng(name)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    nz = lambda slope, lo: fbm(r, slope, lo, shape=(1024, 1024))[:H, :W]
    d = np.hypot(x / W - 0.5, y / H - 0.5) * 2 + (nz(2.0, 3) - 0.5) * 0.9 + (nz(1.4, 14) - 0.5) * 0.22
    m = 1 - smooth(0.66, 0.70, d)
    rim = np.exp(-((d - 0.65) / 0.028) ** 2)
    drop = np.zeros((H, W), np.float32)
    for _ in range(150):
        ang, rad = r.uniform(0, 6.3), r.uniform(0.3, 0.47)
        add_dot(drop, W * (0.5 + rad * np.cos(ang)), H * (0.5 + rad * np.sin(ang)), r.uniform(1, 9) * r.random() + 1, r.uniform(0.3, 0.9), 0.3)
    if variant == 0:  # black oily spill
        col = np.broadcast_to(rgb(24, 20, 17), (H, W, 3)) * (0.7 + 0.8 * nz(1.7, 5))[..., None]
        a = m * (0.55 + 0.4 * smooth(0.3, 0.7, nz(2.0, 4))) + rim * 0.25 + drop
    else:  # brown dried liquid with rings
        col = mix(np.broadcast_to(rgb(92, 62, 34), (H, W, 3)), rgb(50, 32, 20), rim)
        d2 = d + (nz(1.9, 5) - 0.5) * 0.5
        a = m * (0.22 + 0.25 * nz(1.5, 8)) + rim * 0.65 + np.exp(-((d2 - 0.42) / 0.022) ** 2) * 0.4 * m + drop * 0.7
    return rgba_of(col, a * (0.85 + 0.3 * nz(0.7, 50)))


# ------------------------------------------------------------------ catalogue
def catalogue():
    """(name, W, H, size_m, kind, rough, factory)"""
    C = []

    def add(name, px, m, kind, rough, fn):
        C.append((name, px[0], px[1], m, kind, rough, fn))

    W_, BLK, RED, BLU, SIL = (232, 230, 220), (22, 20, 22), (176, 34, 28), (34, 70, 160), (178, 182, 188)
    tags = [
        ('VEXO', BLK, dict(extra='KMS')),
        ('MIRZA', RED, dict(under=('OLT', rgb(40, 40, 50)))),
        ('KNAVE', W_, dict(shadow=rgb(*BLK))),
        ('SUB9', BLU, dict(under=('PLUM', rgb(200, 198, 190)), width_k=0.09)),
        ('OZKA', SIL, dict(shadow=rgb(*BLK), width_k=0.1)),
        ('DRIFT7', BLK, dict(width_k=0.06, age=0.25, under=('RAW', rgb(150, 30, 30)))),
        ('NYXE', (226, 82, 148), dict(extra='93', width_k=0.085)),
    ]
    for i, (word, col, kw) in enumerate(tags):
        n = f'tag_{i + 1:02d}'
        add(n, (768, 432), (1.5, 0.84), 'graffiti', 0.5,
            lambda n=n, word=word, col=col, kw=kw: tag(n, 768, 432, word, rgb(*col), **kw))
    throws = [
        ('OZK', (232, 232, 236), (150, 156, 170), BLK, (60, 62, 74), [('VEXO', rgb(*RED)), ('SUB', rgb(*BLU))], 0.0),
        ('MOTH', (250, 214, 60), (232, 108, 30), BLK, (120, 40, 24), [('KNAVE', rgb(*BLK)), ('NYX', rgb(*W_))], 0.0),
        ('PLUM', (172, 92, 196), (246, 130, 160), (236, 234, 224), (40, 22, 60), [('MIRZA', rgb(*BLK)), ('OLT', rgb(*BLK))], 0.05),
        ('VEX', (86, 200, 190), (30, 100, 150), BLK, (16, 44, 66), [('DRIFT', rgb(*W_)), ('RAW', rgb(*RED))], 0.18),
    ]
    for i, (word, f1, f2, ol, sh, bg, age) in enumerate(throws):
        n = f'throw_{i + 1:02d}'
        add(n, (1088, 640), (2.2, 1.29), 'graffiti', 0.45,
            lambda n=n, a=(word, f1, f2, ol, sh, bg, age): throwup(n, 1088, 640, *a))
    pieces = [
        ('KNAVE', [(255, 232, 92), (240, 108, 36), (170, 30, 62)], (40, 92, 150), BLK, (236, 238, 232),
         [('KMS', W_), ('SUB9', W_), ('VEXO', BLK)], 0.0),
        ('MIRZA', [(186, 244, 208), (38, 170, 190), (44, 60, 150)], (122, 42, 104), BLK, (250, 222, 90),
         [('OZK', W_), ('NYXE', BLK)], 0.05),
        ('DRIFT', [(250, 190, 214), (214, 60, 90), (88, 24, 60)], (66, 112, 70), (20, 16, 18), (232, 230, 220),
         [('PLUM', W_), ('OLT', BLK), ('MOTH', SIL)], 0.15),
    ]
    for i, (word, cols, bg, ol, key, ut, age) in enumerate(pieces):
        n = f'piece_{i + 1:02d}'
        add(n, (1792, 736), (3.9, 1.6), 'graffiti', 0.45,
            lambda n=n, a=(word, cols, bg, ol, key, ut, age): piece(n, 1792, 736, *a))
    for i in range(5):
        n = f'poster_{i + 1:02d}'
        add(n, (416, 594), (0.6, 0.857), 'poster', 0.75, lambda n=n, i=i: poster(n, 448, 640, i))
    for i in range(4):
        n = f'sheet_{i + 1:02d}'
        add(n, (376, 511), (0.38, 0.517), 'paper', 0.8, lambda n=n, i=i: sheet(n, 400, 544, i))
    for i in range(6):
        n = f'stain_{i + 1:02d}'
        px, m = ((384, 548), (1.1, 1.57)) if i != 0 else ((560, 448), (1.8, 1.44))
        add(n, px, m, 'stain', 0.85 if i != 3 else 0.6, lambda n=n, i=i, px=px: water_stain(n, *px, i))
    for i in range(3):
        n = f'crack_{i + 1:02d}'
        add(n, (512, 512), (1.2, 1.2), 'crack', 0.9, lambda n=n, i=i: crack(n, 512, 512, i))
    for i in range(2):
        n = f'floor_{i + 1:02d}'
        add(n, (512, 512), (1.3, 1.3), 'stain', 0.2 if i == 0 else 0.6, lambda n=n, i=i: floor_stain(n, 512, 512, i))
    return C


def pack(items, pad=6):
    """shelf-free skyline packer (items: name,w,h). returns {name:(x,y)}."""
    sky = np.zeros(ATLAS, np.int32)
    pos = {}
    for name, w, h in sorted(items, key=lambda t: (-t[2], -t[1], t[0])):
        W, H = w + pad, h + pad
        best = None
        for x in [0] + list(np.nonzero(np.diff(sky))[0] + 1) + [ATLAS - W]:
            if x + w > ATLAS or x < 0:
                continue
            y = int(sky[x:x + W].max())
            if y + h <= ATLAS and (best is None or (y, x) < best):
                best = (y, int(x))
        if best is None:
            raise RuntimeError(f'atlas full at {name}')
        y, x = best
        pos[name] = (x, y)
        sky[x:x + W] = y + H
    return pos


def finish(res, W, H):
    if isinstance(res, np.ndarray) and res.shape[:2] != (H, W):  # printed matter: downsample
        u8 = (np.clip(res, 0, 1) * 255 + 0.5).astype(np.uint8)
        res = np.asarray(Image.fromarray(u8, 'RGBA').resize((W, H), Image.LANCZOS)).astype(np.float32) / 255
    if isinstance(res, Layer):
        res = res.rgba()
        res[..., 3] = edge_fade(res[..., 3], 8)
    a = res[..., 3]
    col = res[..., :3].astype(np.float32)
    # bleed colour into transparent texels (avoids dark fringes under filtering)
    solid = a > 0.02
    if (~solid).any() and solid.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~solid, return_indices=True)
        col = col[iy, ix]
    return (np.clip(np.dstack([col, a]), 0, 1) * 255 + 0.5).astype(np.uint8)


def render(name):
    for c in catalogue():
        if c[0] == name:
            return name, finish(c[6](), c[1], c[2])


def build(root, sheet_dir=None, only=None):
    from multiprocessing import Pool
    C = catalogue()
    pos = pack([(c[0], c[1], c[2]) for c in C])
    atlas = np.zeros((ATLAS, ATLAS, 4), np.uint8)
    meta = {}
    with Pool(3) as p:
        for name, img in p.imap_unordered(render, [c[0] for c in C]):
            x, y = pos[name]
            h, w = img.shape[:2]
            atlas[y:y + h, x:x + w] = img
            print('decal', name, flush=True)
    for name, w, h, size, kind, rough, _ in C:
        x, y = pos[name]
        meta[name] = {'px': [x, y, x + w, y + h], 'size': list(size), 'kind': kind, 'rough': rough}
    Image.fromarray(atlas, 'RGBA').save(f'{root}/decals.png', compress_level=4)
    with open(f'{root}/decals.json', 'w') as f:
        json.dump(meta, f, indent=1)
    if sheet_dir:
        preview(atlas, meta, root, sheet_dir)


def preview(atlas, meta, root, out_dir):
    """decals composited over real wall textures."""
    import os
    os.makedirs(out_dir, exist_ok=True)

    def wall(name, w, h):
        t = Image.open(f'{root}/textures/{name}_albedo.png').convert('RGB')
        im = Image.new('RGB', (w, h))
        for i in range(0, w, 1024):
            for j in range(0, h, 1024):
                im.paste(t, (i, j))
        return im

    def cell(n, cw, ch, bg):
        x0, y0, x1, y1 = meta[n]['px']
        d = Image.fromarray(atlas[y0:y1, x0:x1])
        d.thumbnail((cw, ch), Image.LANCZOS)
        c = wall(bg, cw, ch)
        c.paste(d, ((cw - d.width) // 2, (ch - d.height) // 2), d)
        ImageDraw.Draw(c).text((4, 2), n, fill=(255, 255, 0))
        return c

    def page(fn, names, cols, cw, ch, bgs):
        rows = (len(names) + cols - 1) // cols
        im = Image.new('RGB', (cols * cw, rows * ch))
        for i, n in enumerate(names):
            im.paste(cell(n, cw, ch, bgs[i % len(bgs)]), ((i % cols) * cw, (i // cols) * ch))
        im.save(f'{out_dir}/{fn}.jpg', quality=90)

    names = list(meta)
    page('d_tags', [n for n in names if n.startswith('tag')], 2, 768, 430, ['concrete_wall', 'brick_painted', 'brick_red'])
    page('d_throws', [n for n in names if n.startswith('throw')], 2, 768, 454, ['brick_red', 'concrete_wall'])
    page('d_pieces', [n for n in names if n.startswith('piece')], 1, 1500, 616, ['concrete_wall', 'brick_painted', 'plaster_dirty'])
    page('d_paper', [n for n in names if n.startswith(('poster', 'sheet'))], 5, 300, 430, ['plaster_dirty', 'concrete_wall'])
    page('d_stains', [n for n in names if n.startswith(('stain', 'crack', 'floor'))], 4, 384, 420, ['plaster_dirty', 'concrete_wall'])
    Image.alpha_composite(Image.new('RGBA', (ATLAS, ATLAS), (90, 90, 90, 255)), Image.fromarray(atlas)).resize((1024, 1024)).convert('RGB').save(f'{out_dir}/d_atlas.jpg')

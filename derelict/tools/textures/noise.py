"""Periodic noise, filtering and map-derivation helpers. Everything tiles."""
import zlib
import numpy as np
from scipy import ndimage, fft
from scipy.spatial import cKDTree
from PIL import Image, ImageDraw

N = 1024


def rng(name, k=0):
    return np.random.default_rng([zlib.crc32(name.encode()), k])


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a + 1e-9), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    """Blend colours/images; t is a scalar field (H,W) or scalar."""
    a = np.asarray(a, np.float32)
    b = np.asarray(b, np.float32)
    t = np.asarray(t, np.float32)
    if t.ndim == 2 and (a.ndim in (1, 3) or b.ndim in (1, 3)):
        t = t[..., None]
    return a + (b - a) * t


def rgb(r, g, b):
    return np.array([r, g, b], np.float32) / 255.0


def fbm(r, slope=1.8, lo=1.0, hi=None, shape=(N, N), aniso=(1.0, 1.0)):
    """Spectral noise, periodic, normalised to [0,1] (percentile stretch).
    lo/hi: band limits in cycles per image. aniso scales frequencies (x,y):
    a large value on an axis makes features SHORT along that axis."""
    h, w = shape
    spec = fft.rfft2(r.standard_normal(shape).astype(np.float32), workers=1)
    fy = np.fft.fftfreq(h)[:, None] * h
    fx = np.fft.rfftfreq(w)[None, :] * w
    f = np.sqrt((fx / aniso[0]) ** 2 + (fy / aniso[1]) ** 2)
    amp = (f + 1e-6) ** (-slope)
    amp *= smooth(lo * 0.5, lo, f)
    if hi:
        amp *= 1 - smooth(hi, hi * 1.6, f)
    amp[0, 0] = 0
    out = fft.irfft2(spec * amp.astype(np.float32), s=shape, workers=1)
    a, b = np.percentile(out[::3, ::3], [0.6, 99.4])
    return np.clip((out - a) / (b - a + 1e-9), 0, 1).astype(np.float32)


def grid(n=N):
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    return x, y


def sample(img, x, y):
    """Bilinear periodic sampling."""
    return ndimage.map_coordinates(img, [y, x], order=1, mode='grid-wrap').astype(np.float32)


def warp(img, dx, dy):
    x, y = grid(img.shape[0])
    return sample(img, x + dx, y + dy)


def worley(r, npts, shape=(N, N), warp_amp=0.0, stretch=(1.0, 1.0)):
    """returns (F1, F2, cell id) with F in pixels, periodic."""
    h, w = shape
    sx, sy = stretch
    pts = r.random((npts, 2)) * [w / sx, h / sy]
    tree = cKDTree(pts, boxsize=[w / sx, h / sy])
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    if warp_amp:
        x = x + (fbm(r, 1.7, 3, shape=shape) - 0.5) * warp_amp
        y = y + (fbm(r, 1.7, 3, shape=shape) - 0.5) * warp_amp
    q = np.stack([(x / sx) % (w / sx), (y / sy) % (h / sy)], -1).reshape(-1, 2)
    q = np.minimum(q, np.array([w / sx, h / sy]) - 1e-3)
    d, i = tree.query(q, k=2)
    return (d[:, 0].reshape(shape).astype(np.float32), d[:, 1].reshape(shape).astype(np.float32),
            i[:, 0].reshape(shape))


def blur(a, s):
    if a.ndim == 3:
        return np.stack([blur(a[..., i], s) for i in range(a.shape[2])], -1)
    if s > 6:
        return ndimage.gaussian_filter(a, s, mode='wrap', truncate=2.5)
    return ndimage.gaussian_filter(a, s, mode='wrap', truncate=3.0)


def cracks(r, ncells, width, warp_amp=60, keep=0.5):
    """Thin crack network mask 0..1."""
    f1, f2, _ = worley(r, ncells, warp_amp=warp_amp)
    x, y = grid()
    fine = (fbm(r, 1.3, 20) - 0.5) * 9
    e = sample(f2 - f1, x + fine, y + fine[::-1])
    gate = smooth(1 - keep - 0.06, 1 - keep + 0.12, fbm(r, 2.0, 2))
    wmod = width * (0.3 + 1.4 * fbm(r, 1.6, 4))
    return (1 - smooth(wmod * 0.4, wmod * 1.4, e)) * gate


class Canvas:
    """L-mode drawing with wrap-around (draw shapes at 9 offsets)."""

    def __init__(self, n=N, bg=0, mode='L'):
        self.n = n
        self.im = Image.new(mode, (n, n), bg)
        self.d = ImageDraw.Draw(self.im)

    def _offs(self, xs, ys):
        n = self.n
        ox = [0] + ([n] if min(xs) < 0 else []) + ([-n] if max(xs) >= n else [])
        oy = [0] + ([n] if min(ys) < 0 else []) + ([-n] if max(ys) >= n else [])
        return [(a, b) for a in ox for b in oy]

    def poly(self, pts, fill):
        for a, b in self._offs([p[0] for p in pts], [p[1] for p in pts]):
            self.d.polygon([(float(x + a), float(y + b)) for x, y in pts], fill=fill)

    def line(self, pts, fill, width=1):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        for a, b in self._offs([min(xs) - width, max(xs) + width], [min(ys) - width, max(ys) + width]):
            self.d.line([(float(x + a), float(y + b)) for x, y in pts], fill=fill, width=int(width), joint='curve')

    def ellipse(self, cx, cy, rx, ry, fill):
        for a, b in self._offs([cx - rx, cx + rx], [cy - ry, cy + ry]):
            self.d.ellipse([cx - rx + a, cy - ry + b, cx + rx + a, cy + ry + b], fill=fill)

    def arr(self):
        a = np.asarray(self.im).astype(np.float32)
        return a / 255.0 if self.im.mode == 'L' else a


def blob(r, cx, cy, radius, n=9, jag=0.45):
    a = np.sort(r.random(n) * 2 * np.pi)
    rr = radius * (1 - jag + 2 * jag * r.random(n))
    return [(cx + np.cos(t) * q, cy + np.sin(t) * q) for t, q in zip(a, rr)]


def speckle(r, count, rmin, rmax, soft=0.6, n=N):
    """Random round dots, returns (mask, per-dot random value field)."""
    c = Canvas(n)
    v = Canvas(n)
    for _ in range(count):
        x, y = r.random(2) * n
        s = rmin + (rmax - rmin) * r.random() ** 3
        pts = blob(r, x, y, s, 7, 0.35)
        c.poly(pts, 255)
        v.poly(pts, int(r.integers(1, 255)))
    m = c.arr()
    return (blur(m, soft) if soft else m), v.arr()


def normal_map(height_m, meters_per_tile):
    """height in metres -> OpenGL tangent normal (0..1)."""
    px = meters_per_tile / height_m.shape[1]
    h = height_m
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * px)
    dy_img = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * px)
    n = np.stack([-dx, dy_img, np.ones_like(h)], -1)  # +v is image up
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def ao_map(height_m, strength=1.0):
    """Cavity AO from height relative to local neighbourhoods."""
    occ = 0
    for s, scale, wgt in ((2, 0.002, 0.25), (7, 0.006, 0.4), (24, 0.018, 0.35)):
        d = np.clip((blur(height_m, s) - height_m) / scale, 0, 1)
        occ = occ + d * wgt
    return np.clip(1 - strength * occ, 0.25, 1)


def save_rgb(path, a):
    a = np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(a).save(path, compress_level=4)

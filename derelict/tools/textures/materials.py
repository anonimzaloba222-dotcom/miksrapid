"""The 24 tileable PBR materials. Each returns dict(albedo, height[m], rough, metal[, alpha, ao])."""
import numpy as np
from scipy import ndimage
from noise import *

METERS = {
    'brick_red': 2.0, 'brick_painted': 2.0, 'plaster_peeling': 2.5, 'plaster_dirty': 2.5,
    'concrete_floor': 3.0, 'concrete_wall': 3.0, 'concrete_ceiling': 3.0, 'wood_floor': 2.0,
    'wood_planks': 2.0, 'rust_metal': 1.5, 'painted_metal': 1.5, 'fabric_mattress': 1.0,
    'fabric_nylon': 0.8, 'fabric_sofa': 0.8, 'cardboard': 1.0, 'paper_litter': 1.2, 'rubble': 1.5,
    'dirt': 2.0, 'tile_dirty': 1.2, 'plastic': 0.8, 'charred': 1.0, 'leaf': 0.4,
    'ground_exterior': 4.0, 'facade_exterior': 6.0,
}
ORDER = list(METERS)


def out(albedo, height, rough, metal=0.0, **kw):
    d = dict(albedo=albedo.astype(np.float32), height=height.astype(np.float32),
             rough=np.broadcast_to(rough, (N, N)).astype(np.float32),
             metal=np.broadcast_to(metal, (N, N)).astype(np.float32))
    d.update(kw)
    return d


def solid(c):
    return np.broadcast_to(c, (N, N, 3)).astype(np.float32).copy()


def mottle(r, col, amt=0.12, slope=2.0, lo=2):
    return col * (1 + (fbm(r, slope, lo) - 0.5)[..., None] * 2 * amt)


def grain(r, a, amt=0.06):
    return a * (1 + (fbm(r, 0.3, 100) - 0.5)[..., None] * 2 * amt)


def drips(r, count, maxlen=500):
    """vertical run-off streak mask."""
    c = np.zeros((N, N), np.float32)
    for _ in range(count):
        x0 = r.integers(0, N)
        y0 = r.integers(0, N)
        L = int(r.integers(maxlen // 5, maxlen))
        w = r.uniform(2, 16)
        t = np.arange(L)
        wob = np.cumsum(r.normal(0, 0.18, L))
        xs = np.arange(-int(w * 2) - 1, int(w * 2) + 2)
        prof = np.exp(-(((xs[None, :] - wob[:, None] + np.rint(wob)[:, None]) / w) ** 2))
        fade = (np.minimum(t / 14, 1) * (1 - t / L) ** 0.8 * r.uniform(0.35, 1))[:, None]
        rows = (y0 + t) % N
        cols = (x0 + np.rint(wob).astype(int)[:, None] + xs[None, :]) % N
        np.maximum.at(c, (rows[:, None], cols), (prof * fade).astype(np.float32))
    return c * (0.55 + 0.45 * fbm(r, 1.2, 8, aniso=(1.0, 0.12)))


# ---------------------------------------------------------------- brick
def brick_layout(r):
    """26 courses x 9 bricks per 2 m, running bond, chipped wobbly edges."""
    rows, cols = 26, 9
    x, y = grid()
    wx = (fbm(r, 1.6, 8) - 0.5) * 9 + (fbm(r, 1.0, 60) - 0.5) * 4
    wy = (fbm(r, 1.6, 8) - 0.5) * 8 + (fbm(r, 1.0, 60) - 0.5) * 4
    X, Y = x + wx, y + wy
    ch, bw = N / rows, N / cols
    ri = np.floor(Y / ch).astype(int) % rows
    rowoff = (np.arange(rows) % 2) * 0.5 + r.uniform(-0.07, 0.07, rows)
    u = X / bw + rowoff[ri]
    ci = np.floor(u).astype(int) % cols
    bid = ri * cols + ci
    lx = (u - np.floor(u)) * bw
    ly = (Y / ch - np.floor(Y / ch)) * ch
    mort = 2.6
    d = np.minimum(np.minimum(lx - mort, bw - mort - lx), np.minimum(ly - mort, ch - mort - ly))
    # chips: bites out of edges and corners
    chip = smooth(0.66, 0.82, fbm(r, 1.5, 14))
    d = d - chip * 9
    cx = np.minimum(lx, bw - lx)
    cy = np.minimum(ly, ch - ly)
    d = np.minimum(d, (cx + cy) - 12 - smooth(0.55, 0.9, fbm(r, 1.4, 20)) * 14)
    return bid, d, rows * cols


def brick_base(r):
    bid, d, nb = brick_layout(r)
    pal = np.array([rgb(146, 72, 52), rgb(162, 86, 58), rgb(128, 61, 48), rgb(170, 103, 70),
                    rgb(108, 54, 46), rgb(152, 80, 62), rgb(92, 60, 58), rgb(176, 118, 84),
                    rgb(138, 70, 50), rgb(156, 90, 66)], np.float32)
    weights = np.array([.18, .17, .15, .09, .08, .12, .04, .04, .08, .05])
    col = pal[r.choice(len(pal), nb, p=weights / weights.sum())] * r.uniform(0.82, 1.15, (nb, 1))
    a = col[bid].astype(np.float32)
    a = mottle(r, a, 0.20, 1.6, 6)
    a = grain(r, a, 0.14)
    # kiln flashing: darker burnt ends / patches
    flash = smooth(0.55, 0.85, fbm(r, 1.7, 6, aniso=(0.5, 1.6))) * (r.random(nb) < 0.5)[bid]
    a = mix(a, a * rgb(150, 130, 135), flash * 0.7)
    # pits and speckles
    pits, _ = speckle(r, 2600, 0.8, 4.5, 0.5)
    a = mix(a, a * 0.55, pits)
    lsp, _ = speckle(r, 1500, 0.6, 2.2, 0.4)
    a = mix(a, rgb(196, 168, 142), lsp * 0.6)

    face = smooth(-1.0, 3.5, d)
    tilt = r.uniform(-1, 1, (nb, 3))
    x, y = grid()
    proud = tilt[:, 0][bid] * 0.0018
    hb = (0.010 + proud + (fbm(r, 2.0, 10) - 0.5) * 0.004 + (fbm(r, 1.2, 60) - 0.5) * 0.0018
          - pits * 0.0022)
    broken = smooth(0.72, 0.8, fbm(r, 1.8, 7))
    hb = hb - broken * (0.004 + 0.003 * fbm(r, 1.4, 30))
    a = mix(a, a * 1.18 + 0.02, broken * 0.45)

    mc = mottle(r, solid(rgb(152, 141, 125)), 0.22, 1.7, 5)
    mc = grain(r, mc, 0.3)
    grit, gv = speckle(r, 9000, 0.7, 2.6, 0.3)
    mc = mix(mc, mc * (0.55 + gv[..., None] * 0.9), grit)
    miss = smooth(0.55, 0.85, fbm(r, 2.0, 4))  # crumbled-out joints
    hm = (-0.001 - 0.009 * miss + (fbm(r, 1.2, 40) - 0.5) * 0.004 + grit * 0.0015)
    mc = mix(mc, mc * 0.5, miss * 0.8)

    a = mix(mc, a, face)
    h = hm * (1 - face) + hb * face
    rough = mix(np.full((N, N), 0.96), 0.82 + 0.12 * fbm(r, 1.5, 10), face)
    return a, h, rough, face, bid


def weathering(r, a, rough, eff=0.7, soot=0.6, damp=0.5):
    e = smooth(0.58, 0.85, fbm(r, 2.0, 2)) * (0.3 + 0.7 * smooth(0.25, 0.75, fbm(r, 1.1, 20)))
    a = mix(a, rgb(206, 198, 184), e * eff)
    s = smooth(0.52, 0.95, fbm(r, 2.2, 1.5))
    a = mix(a, a * rgb(92, 86, 84), s * soot * 0.6)
    dr = drips(r, 70, 600)
    a = mix(a, a * rgb(128, 116, 100), dr * damp)
    return a, np.clip(rough - dr * 0.12, 0, 1)


def brick_red():
    r = rng('brick_red')
    a, h, rough, face, bid = brick_base(r)
    a, rough = weathering(r, a, rough)
    return out(a, h, rough)


def brick_painted():
    r = rng('brick_painted')
    a, h, rough, face, bid = brick_base(r)
    paint = mottle(r, solid(rgb(188, 180, 160)), 0.10, 2.2, 2)
    paint = grain(r, paint, 0.06)
    # peeled / flaked areas: hard-edged, mostly following warped noise
    n = 0.76 * fbm(r, 2.0, 3) + 0.24 * fbm(r, 1.6, 20)
    keep = smooth(0.415, 0.425, n)
    lip = keep * (1 - smooth(0.425, 0.47, n))
    paint = mix(paint, paint * 1.12, lip)
    low = mottle(r, solid(rgb(120, 134, 118)), 0.1)  # older green coat
    keep2 = smooth(0.37, 0.378, n + (fbm(r, 2.0, 12) - 0.5) * 0.08)
    a = mix(a, low, keep2 * (1 - keep))
    a = mix(a, paint, keep)
    h = mix(h, blur(h, 2.2) + 0.0008 + (fbm(r, 1.3, 50) - 0.5) * 0.0006, keep) + lip * 0.0007
    rough = mix(rough, 0.6 + 0.2 * fbm(r, 1.5, 8), keep)
    a, rough = weathering(r, a, rough, eff=0.25, soot=0.7, damp=0.7)
    return out(a, h, rough)


# ---------------------------------------------------------------- plaster
def peel_mask(n, t, edge=0.006):
    return smooth(t - edge, t + edge, n)


def plaster_peeling():
    r = rng('plaster_peeling')
    ba, bh, brough, _, _ = brick_base(rng('brick_red', 3))
    ba = mix(ba, rgb(150, 138, 122), 0.25)  # mortar dust on exposed brick
    paint = mottle(r, solid(rgb(122, 146, 134)), 0.10, 2.2, 2)
    paint = grain(r, paint, 0.04)
    skim = mottle(r, solid(rgb(198, 188, 166)), 0.11, 1.9, 4)
    skim = grain(r, skim, 0.09)
    scratch = mottle(r, solid(rgb(146, 126, 102)), 0.18, 1.7, 5)
    scratch = grain(r, scratch, 0.25)
    sp, sv = speckle(r, 5000, 0.8, 3, 0.3)
    scratch = mix(scratch, scratch * (0.6 + sv[..., None] * 0.8), sp)

    base = 0.75 * fbm(r, 2.1, 2) + 0.25 * fbm(r, 1.3, 18)
    hole = fbm(r, 2.4, 1.5) * 0.8 + fbm(r, 1.3, 14) * 0.2
    q = lambda v: np.percentile(base[::4, ::4], v)
    paint_keep = peel_mask(base, q(36))
    skim_keep = np.maximum(paint_keep, peel_mask(hole, np.percentile(hole[::4, ::4], 27)))
    scr_keep = np.maximum(skim_keep, peel_mask(hole, np.percentile(hole[::4, ::4], 17)))

    # lath strips visible in part of the deepest layer
    x, y = grid()
    ly = (y + (fbm(r, 1.8, 3) - 0.5) * 10) / (N / 34)
    lf = ly - np.floor(ly)
    lath = smooth(0.08, 0.16, lf) * (1 - smooth(0.72, 0.8, lf))
    wood = mottle(r, solid(rgb(112, 82, 56)), 0.3, 1.6, 4)
    wood *= 1 + (fbm(r, 1.2, 4, aniso=(1, 14)) - 0.5)[..., None] * 0.7
    cavity = mix(solid(rgb(38, 30, 24)), wood, lath)
    lathzone = smooth(0.49, 0.51, fbm(r, 2.3, 2))
    deep_a = mix(ba, cavity, lathzone)
    deep_h = mix(bh - 0.012, -0.022 + lath * 0.008, lathzone)

    a = mix(deep_a, scratch, scr_keep)
    a = mix(a, skim, skim_keep)
    a = mix(a, paint, paint_keep)
    cr = cracks(r, 34, 2.0, 70, 0.55)
    a = mix(a, a * 0.45, cr * skim_keep)
    h_scr = 0.004 + (fbm(r, 1.2, 40) - 0.5) * 0.004 + sp * 0.001
    h_skim = 0.011 + (fbm(r, 2.0, 5) - 0.5) * 0.002
    h_paint = h_skim + 0.0008 + (fbm(r, 1.4, 60) - 0.5) * 0.0004
    h = mix(deep_h, h_scr, scr_keep)
    h = mix(h, h_skim, skim_keep)
    h = mix(h, h_paint, paint_keep)
    # curled lips along peel boundary
    lip = paint_keep * (1 - smooth(q(36), q(36) + 0.035, base))
    h = h + lip * 0.0022
    a = mix(a, a * 1.14, lip * 0.8)
    under = blur(paint_keep, 4) * (1 - paint_keep)
    a = a * (1 - 0.35 * under[..., None])
    h = h - cr * 0.002 * skim_keep
    rough = mix(0.95, 0.88, skim_keep)
    rough = mix(rough, 0.55 + 0.2 * fbm(r, 1.6, 6), paint_keep)
    a, rough = weathering(r, a, rough, eff=0.15, soot=0.55, damp=0.8)
    return out(a, h, rough)


def plaster_dirty():
    r = rng('plaster_dirty')
    a = mottle(r, solid(rgb(186, 172, 146)), 0.12, 2.1, 2)
    a = grain(r, a, 0.06)
    patch = smooth(0.66, 0.665, fbm(r, 2.2, 3))
    a = mix(a, mottle(r, solid(rgb(204, 199, 186)), 0.06), patch)
    yellow = smooth(0.45, 0.85, fbm(r, 2.2, 2))
    a = mix(a, a * rgb(226, 196, 140), yellow * 0.38)
    ring = fbm(r, 2.3, 2)
    stain = smooth(0.66, 0.74, ring)
    edge = smooth(0.655, 0.672, ring) * (1 - smooth(0.674, 0.71, ring))
    a = mix(a, a * rgb(206, 176, 128), stain * 0.38)
    a = mix(a, a * rgb(150, 116, 80), edge * 0.45)
    grime = smooth(0.5, 0.9, fbm(r, 1.9, 4))
    a = mix(a, a * rgb(122, 112, 100), grime * 0.4)
    a = mix(a, a * rgb(108, 96, 78), drips(r, 110, 700) * 0.55)
    cr = cracks(r, 24, 1.7, 90, 0.5)
    a = mix(a, a * 0.4, cr * 0.9)
    holes, _ = speckle(r, 80, 2, 10, 0.7)
    a = mix(a, rgb(120, 108, 92), holes)
    scr = Canvas()
    for _ in range(110):
        p = r.random(2) * N
        ang = r.uniform(0, np.pi)
        L = r.uniform(8, 90)
        scr.line([p, p + L * np.array([np.cos(ang), np.sin(ang) * 0.5])], int(r.integers(80, 255)), 1)
    s = scr.arr()
    a = mix(a, a * 0.6, s * 0.7)
    h = ((fbm(r, 2.2, 3) - 0.5) * 0.006 + (fbm(r, 1.0, 80) - 0.5) * 0.0007 - cr * 0.0025
         - holes * 0.004 - s * 0.0006 + blur(patch, 1.5) * 0.0012)
    rough = 0.84 + 0.12 * fbm(r, 1.5, 8) - patch * 0.05
    return out(a, h, rough)


# ---------------------------------------------------------------- concrete
def concrete_base(r, col, pits_n=1800):
    a = mottle(r, solid(col), 0.16, 2.0, 2)
    a = mottle(r, a, 0.09, 1.4, 16)
    a = grain(r, a, 0.10)
    sp, sv = speckle(r, 7000, 0.7, 2.8, 0.4)
    a = mix(a, a * (0.55 + sv[..., None] * 0.95), sp * 0.8)
    pits, _ = speckle(r, pits_n, 0.8, 5.5, 0.6)
    a = mix(a, a * 0.55, pits)
    h = (fbm(r, 2.2, 4) - 0.5) * 0.005 + (fbm(r, 1.0, 60) - 0.5) * 0.0012 - pits * 0.0025
    return a, h


def concrete_floor():
    r = rng('concrete_floor')
    a, h = concrete_base(r, rgb(128, 122, 112))
    rough = 0.72 + 0.18 * fbm(r, 1.6, 6)
    # oil / water stains
    for col, th, amt, rg, k in ((rgb(52, 44, 34), 0.72, 0.75, 0.38, 3), (rgb(96, 76, 52), 0.6, 0.5, 0.75, 2)):
        n = fbm(r, 2.1, k) * 0.85 + fbm(r, 1.3, 25) * 0.15
        m = smooth(th, th + 0.04, n)
        rim = m * (1 - smooth(th + 0.03, th + 0.09, n))
        a = mix(a, mix(a, col, 0.6), m * amt)
        a = mix(a, a * 0.7, rim * 0.6)
        rough = mix(rough, rg, m * amt)
    # dried mud: caked patches with shrinkage cracks
    n = fbm(r, 2.0, 2) * 0.8 + fbm(r, 1.3, 20) * 0.2
    mud = smooth(0.62, 0.72, n)
    f1, f2, _ = worley(r, 650, warp_amp=18)
    mcr = (1 - smooth(1.0, 3.5, f2 - f1)) * smooth(0.68, 0.76, n)
    mc = mottle(r, solid(rgb(138, 114, 84)), 0.2, 1.6, 6)
    a = mix(a, grain(r, mc, 0.18), mud * 0.92)
    a = mix(a, a * 0.5, mcr)
    h = h + mud * 0.0035 - mcr * 0.0025
    rough = mix(rough, 0.95, mud)
    # boot prints in the dust
    fp = Canvas()
    for t in range(5):
        p = r.random(2) * N
        ang = r.uniform(0, 2 * np.pi)
        for s in range(6):
            ang += r.normal(0, 0.12)
            f = np.array([np.cos(ang), np.sin(ang)])
            side = np.array([-f[1], f[0]])
            c = p + f * s * 150 + side * (28 if s % 2 else -28)

            def P(u, v):
                return c + f * u + side * v
            sole = [P(-8, -17), P(20, -23), P(50, -18), P(62, 0), P(50, 17), P(18, 21), P(-8, 14)]
            heel = [P(-56, -14), P(-26, -17), P(-24, 15), P(-54, 14), P(-62, 0)]
            alpha = int(r.integers(120, 255))
            fp.poly(sole, alpha)
            fp.poly(heel, alpha)
            for u in list(range(-52, -26, 8)) + list(range(-2, 56, 9)):
                fp.line([P(u + 4, -24), P(u - 3, 0), P(u + 4, 24)], 0, 3)
    f = blur(fp.arr(), 1.0) * smooth(0.2, 0.65, fbm(r, 1.2, 30))
    a = mix(a, rgb(92, 74, 54), f * 0.6)
    h = h - f * 0.0012
    cr = cracks(r, 14, 3.2, 110, 0.6)
    hair = cracks(r, 60, 1.2, 50, 0.3)
    a = mix(a, a * 0.32, np.maximum(cr, hair * 0.7))
    h = h - cr * 0.006 - hair * 0.0015
    # grit & pebbles
    g, gv = speckle(r, 2600, 1.0, 7, 0.4)
    gc = mix(rgb(84, 70, 54), rgb(184, 170, 148), gv)
    a = mix(a, gc, g * 0.95)
    h = h + g * (0.001 + gv * 0.0035)
    dust = smooth(0.35, 0.85, fbm(r, 1.8, 3))
    a = mix(a, rgb(150, 134, 108), dust * 0.28)
    return out(a, h, np.clip(rough + dust * 0.08, 0, 1))


def concrete_wall():
    r = rng('concrete_wall')
    a, h = concrete_base(r, rgb(142, 137, 127), 3500)
    x, y = grid()
    # formwork: 2 x 2.5 panels per tile, seams and tie holes
    wob = (fbm(r, 1.8, 6) - 0.5) * 3
    sx = np.abs(((x + wob) % 512) - 3)
    sy = np.abs(((y + wob) % 341.33) - 3)
    seam = np.maximum(1 - smooth(0.8, 3.0, sx), 1 - smooth(0.8, 3.0, sy))
    a = mix(a, a * 0.62, seam * 0.8)
    h = h - seam * 0.0015 + blur(seam, 4) * 0.003
    ph = np.floor(((x + wob) % 1024) / 512) + 2 * np.floor(y / 341.33)
    a = a * (1 + (np.array([0.03, -0.05, -0.02, 0.05, 0.0, -0.04, 0, 0])[ph.astype(int) % 8])[..., None])
    tie = Canvas()
    ring = Canvas()
    for i in range(4):
        for j in range(3):
            cx, cy = 128 + 256 * i, 90 + 341 * j
            tie.ellipse(cx, cy, 10, 10, 255)
            ring.ellipse(cx, cy, 17, 17, 255)
    t = blur(tie.arr(), 1)
    a = mix(a, rgb(58, 46, 36), t * 0.9)
    a = mix(a, rgb(140, 92, 54), (blur(ring.arr(), 5) * drips(r, 260, 400)) * 0.9)
    h = h - t * 0.012
    grime = smooth(0.45, 0.9, fbm(r, 2.0, 2))
    a = mix(a, a * rgb(128, 120, 108), grime * 0.6)
    a = mix(a, a * rgb(112, 104, 92), drips(r, 90, 800) * 0.8)
    a = mix(a, rgb(196, 192, 180), smooth(0.68, 0.9, fbm(r, 1.7, 5)) * 0.35)
    cr = cracks(r, 10, 1.8, 100, 0.45)
    a = mix(a, a * 0.4, cr)
    h = h - cr * 0.003
    return out(a, h, 0.8 + 0.14 * fbm(r, 1.5, 8))


def concrete_ceiling():
    r = rng('concrete_ceiling')
    a, h = concrete_base(r, rgb(150, 144, 132), 1400)
    x, y = grid()
    wy = y + (fbm(r, 1.8, 5) - 0.5) * 5
    board = np.floor(wy / 64).astype(int) % 16
    seam = 1 - smooth(0.6, 2.8, np.abs(wy % 64 - 3))
    a *= (1 + r.uniform(-0.07, 0.07, 16)[board])[..., None]
    a *= (1 + (fbm(r, 1.3, 3, aniso=(1, 16)) - 0.5) * 0.18)[..., None]  # board grain imprint
    a = mix(a, a * 0.65, seam)
    h = h + blur(seam, 1.2) * 0.003
    soot = smooth(0.4, 0.95, fbm(r, 2.3, 1.5))
    a = mix(a, a * rgb(80, 74, 68), soot * 0.42)
    ring = fbm(r, 2.2, 2) * 0.9 + fbm(r, 1.3, 20) * 0.1
    st = smooth(0.62, 0.68, ring)
    a = mix(a, a * rgb(196, 160, 110), st * 0.38)
    a = mix(a, a * 0.8, smooth(0.6, 0.625, ring) * (1 - smooth(0.63, 0.68, ring)))
    spall = smooth(0.77, 0.79, fbm(r, 2.0, 3) * 0.75 + fbm(r, 1.3, 20) * 0.25)
    rebar = (1 - smooth(5, 9, np.abs(((x + wy * 0.02) % 128) - 64))) * spall
    a = mix(a, grain(r, a * 0.8, 0.35), spall)
    a = mix(a, mottle(r, solid(rgb(116, 62, 36)), 0.3, 1.4, 20), rebar)
    a = mix(a, rgb(150, 98, 58), blur(rebar, 9) * 0.6)
    h = h - spall * (0.008 + 0.004 * fbm(r, 1.2, 40)) + rebar * 0.006
    cr = cracks(r, 16, 1.8, 80, 0.45)
    a = mix(a, a * 0.45, cr)
    h = h - cr * 0.003
    return out(a, h, 0.86 + 0.1 * fbm(r, 1.5, 8), 0.3 * rebar)


# ---------------------------------------------------------------- wood
def planks(r, nplanks, tones, worn=True, gap=3.0, nail_step=341):
    """boards run along x. returns albedo, height, rough, gapmask."""
    x, y = grid()
    ph = N / nplanks
    Y = y + (fbm(r, 2.0, 3) - 0.5) * 3 + (fbm(r, 1.2, 40) - 0.5) * 1.4
    pi = np.floor(Y / ph).astype(int) % nplanks
    ly = (Y / ph - np.floor(Y / ph)) * ph
    # two boards per course with random butt joints
    j0 = r.uniform(0, N, nplanks)
    jl = r.uniform(0.38, 0.62, nplanks) * N
    X = x + (fbm(r, 1.3, 30) - 0.5) * 5
    rel = (X - j0[pi]) % N
    seg = (rel > jl[pi]).astype(int)
    bid = pi * 2 + seg
    dj = np.minimum(np.minimum(rel, N - rel), np.abs(rel - jl[pi]))
    off = r.uniform(0, N, (nplanks * 2, 2))
    X2 = x + off[bid, 0]
    Y2 = y + off[bid, 1]
    # knots
    knot = np.zeros((N, N), np.float32)
    swirl = np.zeros((N, N), np.float32)
    for b in range(nplanks * 2):
        if r.random() > 0.55:
            continue
        i, s = divmod(b, 2)
        L = jl[i] if s == 0 else N - jl[i]
        kx = (j0[i] + (0 if s == 0 else jl[i]) + r.uniform(0.15, 0.85) * L) % N
        ky = (i + r.uniform(0.25, 0.75)) * ph
        rad = r.uniform(7, 17)
        ddx = (x - kx + N / 2) % N - N / 2
        ddy = (y - ky + N / 2) % N - N / 2
        d = np.sqrt((ddx / 2.0) ** 2 + ddy ** 2)
        sel = bid == b
        knot = np.maximum(knot, (1 - smooth(rad * 0.6, rad, d + (X - x) * 0.5)) * sel)
        swirl += np.exp(-(d / (rad * 2.2)) ** 2) * np.sign(ddy + 0.01) * sel * rad * 1.3
    base = fbm(r, 2.2, 2, aniso=(1, 7))
    g = sample(base, X2, Y2 - swirl)
    rings = 0.5 + 0.5 * np.sin((Y2 - swirl) * 0.33 + g * 26)
    late = smooth(0.62, 0.95, rings)
    fibre = sample(fbm(r, 0.9, 10, aniso=(1, 22)), X2, Y2 - swirl)
    tones = np.array(tones, np.float32)
    col = tones[r.integers(0, len(tones), nplanks * 2)] * r.uniform(0.8, 1.15, (nplanks * 2, 1))
    a = col[bid].astype(np.float32)
    a *= (1 - late * 0.32)[..., None]
    a *= (1 + (fibre - 0.5) * 0.55)[..., None]
    a = mottle(r, a, 0.14, 1.8, 4)
    a = mix(a, a * rgb(92, 70, 56), knot)
    gapw = gap * (0.4 + 1.3 * fbm(r, 1.8, 5))
    gapm = np.maximum(1 - smooth(gapw * 0.6, gapw, np.minimum(ly, ph - ly)), 1 - smooth(1.2, 2.8, dj))
    edge = 1 - smooth(2, 12, np.minimum(np.minimum(ly, ph - ly), dj))
    a = mix(a, a * 0.6, edge * 0.6)
    # splits
    sp = Canvas()
    for _ in range(60):
        p = r.random(2) * N
        pts = [p]
        for k in range(8):
            pts.append(pts[-1] + [r.uniform(6, 20), r.normal(0, 1.8)])
        sp.line(pts, int(r.integers(130, 255)), int(r.integers(1, 3)))
    spl = sp.arr()
    a = mix(a, a * 0.3, spl)
    a = mix(a, rgb(24, 18, 13), gapm)
    # nails
    nc = Canvas()
    hc = Canvas()
    for i in range(nplanks):
        for base_x in [j0[i] + 14, j0[i] - 14, j0[i] + jl[i] + 14, j0[i] + jl[i] - 14] + list(np.arange(60, N, nail_step)):
            for fy in (0.22, 0.78):
                cx = (base_x + r.normal(0, 2)) % N
                cy = (i + fy) * ph + r.normal(0, 2)
                nc.ellipse(cx, cy, 8, 8, 255)
                hc.ellipse(cx, cy, 4.2, 4.2, 255)
    halo = blur(nc.arr(), 4)
    nail = blur(hc.arr(), 0.7)
    a = mix(a, a * rgb(120, 92, 74), halo)
    a = mix(a, mottle(r, solid(rgb(88, 62, 46)), 0.35, 1.2, 40), nail)
    cup = ((ly / ph - 0.5) ** 2 - 0.08) * r.uniform(-0.004, 0.006, nplanks * 2)[bid]
    h = (cup + r.uniform(-0.0015, 0.0015, nplanks * 2)[bid] - gapm * 0.012 - late * 0.0003
         + (fibre - 0.5) * 0.0012 + nail * 0.0015 - spl * 0.002 - knot * 0.0004)
    rough = 0.7 + 0.2 * fibre
    return a, h, rough, gapm, nail


def wood_floor():
    r = rng('wood_floor')
    a, h, rough, gapm, nail = planks(r, 14, [rgb(126, 86, 54), rgb(112, 78, 52), rgb(140, 100, 64), rgb(100, 68, 46)])
    wear = smooth(0.45, 0.8, fbm(r, 2.0, 2) * 0.75 + fbm(r, 1.2, 25) * 0.25)
    a = mix(a, mix(a, rgb(164, 140, 108), 0.55), wear * (1 - gapm))
    rough = mix(rough - 0.25, rough + 0.12, wear)
    grime = smooth(0.45, 0.85, fbm(r, 1.9, 3))
    a = mix(a, a * rgb(108, 96, 82), grime * 0.65)
    dust, dv = speckle(r, 3000, 0.7, 3.5, 0.4)
    a = mix(a, mix(rgb(70, 56, 40), rgb(188, 176, 150), dv), dust * 0.8)
    a = mix(a, rgb(146, 130, 104), smooth(0.4, 0.9, fbm(r, 1.7, 4)) * 0.25)
    a = mix(a, rgb(130, 112, 86), blur(gapm, 3) * 0.3)
    return out(a, h + dust * 0.0008, np.clip(rough + grime * 0.05, 0, 1), nail * 0.5)


def wood_planks():
    r = rng('wood_planks')
    a, h, rough, gapm, nail = planks(r, 8, [rgb(142, 112, 80), rgb(122, 104, 84), rgb(160, 128, 90), rgb(108, 92, 76)],
                                     gap=6.0, nail_step=512)
    grey = smooth(0.35, 0.8, fbm(r, 2.0, 2))
    lum = (a @ np.array([0.3, 0.6, 0.1], np.float32))[..., None]
    a = mix(a, lum * rgb(255, 250, 240), grey * 0.65)
    saw = 0.5 + 0.5 * np.sin((grid()[0] + grid()[1] * 0.25 + fbm(r, 1.6, 8) * 40) * 0.5)
    a *= (1 + (saw - 0.5) * 0.12 * fbm(r, 1.5, 6))[..., None]
    h = h + (saw - 0.5) * 0.0004 + (fbm(r, 1.0, 50, aniso=(1, 10)) - 0.5) * 0.0015
    a = mix(a, a * rgb(100, 90, 80), smooth(0.5, 0.9, fbm(r, 1.9, 3)) * 0.6)
    return out(a, h, np.clip(rough + 0.15, 0, 1), nail * 0.6)


# ---------------------------------------------------------------- metal
def rust_colour(r):
    a = mix(solid(rgb(92, 50, 32)), rgb(150, 82, 40), smooth(0.3, 0.75, fbm(r, 1.7, 4)))
    a = mix(a, rgb(176, 108, 52), smooth(0.6, 0.85, fbm(r, 1.3, 14)))
    a = mix(a, rgb(52, 34, 28), smooth(0.55, 0.85, fbm(r, 1.6, 7)))
    sp, sv = speckle(r, 9000, 0.7, 3, 0.3)
    a = mix(a, mix(rgb(40, 24, 18), rgb(190, 120, 58), sv), sp * 0.75)
    lum = (a @ np.array([0.3, 0.6, 0.1], np.float32))[..., None]
    return grain(r, mix(a, lum, 0.18) * 0.82, 0.18)


def rust_metal():
    r = rng('rust_metal')
    a = rust_colour(r)
    steel = mottle(r, solid(rgb(98, 92, 86)), 0.15)
    n = fbm(r, 1.9, 3) * 0.7 + fbm(r, 1.2, 25) * 0.3
    bare = smooth(0.66, 0.74, n)
    a = mix(a, steel, bare)
    scale = smooth(0.55, 0.57, fbm(r, 1.8, 6))
    pit, _ = speckle(r, 2500, 0.8, 5, 0.6)
    a = mix(a, a * 0.5, pit * (1 - bare))
    a = mix(a, a * rgb(170, 130, 100), drips(r, 60, 500) * 0.7)
    h = (1 - bare) * (0.0012 + scale * 0.0009 + (fbm(r, 1.1, 50) - 0.5) * 0.0014) - pit * 0.0015
    rough = mix(0.86 - 0.1 * scale, 0.45 + 0.2 * fbm(r, 1.4, 10), bare)
    metal = mix(np.full((N, N), 0.2), 0.9, bare)
    return out(a, h, rough, metal)


def painted_metal():
    r = rng('painted_metal')
    a = mottle(r, solid(rgb(168, 168, 164)), 0.07, 2.0, 2)
    a = grain(r, a, 0.025)
    n = fbm(r, 1.8, 3) * 0.6 + fbm(r, 1.2, 30) * 0.4
    q = np.percentile(n, 90)
    chip = smooth(q, q + 0.008, n)
    primer = smooth(q - 0.03, q - 0.02, n)
    a = mix(a, rgb(120, 112, 104), primer)
    a = mix(a, rust_colour(r), chip)
    sc = Canvas()
    for _ in range(220):
        p = r.random(2) * N
        ang = r.normal(0.3, 0.7)
        sc.line([p, p + r.uniform(6, 120) * np.array([np.cos(ang), np.sin(ang)])], int(r.integers(60, 230)), 1)
    s = sc.arr()
    a = mix(a, rgb(204, 200, 192), s * 0.6)
    a = mix(a, rgb(128, 88, 60), np.clip(blur(chip, 7) * 2.5, 0, 1) * drips(r, 200, 300) * 0.8)
    a = mix(a, a * rgb(132, 124, 112), smooth(0.5, 0.9, fbm(r, 1.9, 3)) * 0.55)
    a = mix(a, a * rgb(150, 136, 116), drips(r, 40, 600) * 0.6)
    h = 0.0006 * (1 - primer) - chip * 0.0003 + (fbm(r, 2.2, 4) - 0.5) * 0.002 - s * 0.00015
    rough = mix(0.42 + 0.25 * fbm(r, 1.6, 5), 0.85, chip)
    return out(a, h, rough, mix(chip * 0.3, 0.8, s * 0.5))


# ---------------------------------------------------------------- fabrics
def weave(r, pitch, amp):
    x, y = grid()
    wx = x + (fbm(r, 1.8, 8) - 0.5) * 5
    wy = y + (fbm(r, 1.8, 8) - 0.5) * 5
    k = 2 * np.pi / pitch
    w = np.where((np.floor(wx / pitch) + np.floor(wy / pitch)) % 2 == 0,
                 np.abs(np.sin(wx * k / 2)), np.abs(np.sin(wy * k / 2)))
    return (w.astype(np.float32) - 0.6) * amp


def stains(r, a, rough, layers):
    for col, th, amt, k in layers:
        n = fbm(r, 2.2, k) * 0.82 + fbm(r, 1.3, 20) * 0.18
        m = smooth(th - 0.02, th + 0.14, n)
        rim = smooth(th, th + 0.02, n) * (1 - smooth(th + 0.025, th + 0.07, n))
        a = mix(a, a * col, m * amt * 0.8)
        a = mix(a, a * col, rim * amt * 0.35)
    return a, rough


def fabric_mattress():
    r = rng('fabric_mattress')
    x, y = grid()
    wx = x + (fbm(r, 2.2, 2) - 0.5) * 24
    wy = y + (fbm(r, 2.2, 2) - 0.5) * 24
    a = solid(rgb(190, 180, 160))
    u = wx % 128
    for c0, w, col in ((10, 12, rgb(96, 108, 134)), (28, 3, rgb(96, 108, 134)), (36, 3, rgb(96, 108, 134)),
                       (78, 5, rgb(150, 118, 108))):
        a = mix(a, col, smooth(-1, 1, w / 2 - np.abs(u - c0)) * (0.6 + 0.4 * fbm(r, 1.2, 40)))
    wv = weave(r, 6, 1.0)
    a *= (1 + wv * 0.22)[..., None]
    a = grain(r, mottle(r, a, 0.07), 0.08)
    # quilting buttons on a diamond lattice
    pitch = N / 4
    d1 = np.sqrt((((wx + pitch / 2) % pitch) - pitch / 2) ** 2 + (((wy + pitch / 2) % pitch) - pitch / 2) ** 2)
    d2 = np.sqrt(((wx % pitch) - pitch / 2) ** 2 + ((wy % pitch) - pitch / 2) ** 2)
    d = np.minimum(d1, d2)
    puff = smooth(0, 90, d)
    button = 1 - smooth(9, 13, d)
    crease = np.zeros((N, N), np.float32)
    for sgn in (1, -1):
        q = ((wx + sgn * wy) % pitch)
        crease = np.maximum(crease, (1 - smooth(1, 7, np.minimum(q, pitch - q))) * (1 - smooth(50, 100, d)))
    h = puff * 0.02 + wv * 0.0006 - button * 0.004 - crease * 0.003 + (fbm(r, 2.4, 4) - 0.5) * 0.012
    a = mix(a, a * 0.6, button * 0.6 + crease * 0.35)
    a, _ = stains(r, a, None, [(rgb(212, 180, 118), 0.55, 0.85, 2), (rgb(182, 138, 90), 0.68, 0.8, 3),
                               (rgb(140, 104, 76), 0.76, 0.85, 3)])
    a = mix(a, a * rgb(120, 112, 100), smooth(0.45, 0.9, fbm(r, 1.9, 3)) * 0.5)
    sp, _ = speckle(r, 500, 1, 7, 1.0)
    a = mix(a, a * 0.5, sp * 0.6)
    return out(a, h, 0.93 + 0.05 * fbm(r, 1.5, 8))


def fabric_nylon():
    r = rng('fabric_nylon')
    x, y = grid()
    a = mottle(r, solid(rgb(166, 166, 166)), 0.07, 2.0, 2)
    rip = np.maximum(1 - smooth(0.5, 1.8, np.abs(x % 32 - 16)), 1 - smooth(0.5, 1.8, np.abs(y % 32 - 16)))
    wv = weave(r, 4, 1.0)
    a *= (1 + wv * 0.08 + rip * 0.07)[..., None]
    # creases: ridged noise
    cr1 = 1 - np.abs(fbm(r, 2.3, 3) * 2 - 1)
    cr2 = 1 - np.abs(fbm(r, 2.0, 7) * 2 - 1)
    h = cr1 ** 3 * 0.005 + cr2 ** 4 * 0.0016 + wv * 0.00015 + rip * 0.0002
    a *= (1 + (cr1 ** 6 - 0.3) * 0.08)[..., None]
    a = mix(a, a * rgb(140, 128, 110), smooth(0.5, 0.88, fbm(r, 1.9, 3)) * 0.7)
    sp, _ = speckle(r, 1400, 0.8, 5, 0.8)
    a = mix(a, rgb(96, 82, 62), sp * 0.55)
    return out(a, h, 0.45 + 0.3 * fbm(r, 1.7, 5))


def fabric_sofa():
    r = rng('fabric_sofa')
    wv = weave(r, 8, 1.0)
    a = mottle(r, solid(rgb(150, 148, 144)), 0.09, 2.0, 2)
    th = fbm(r, 0.8, 20, aniso=(1, 6))
    tv = fbm(r, 0.8, 20, aniso=(6, 1))
    a *= (1 + wv * 0.25 + (th - 0.5) * 0.25 + (tv - 0.5) * 0.25)[..., None]
    a = grain(r, a, 0.14)
    pill, pv = speckle(r, 5000, 0.8, 2.6, 0.5)
    a = mix(a, a * (0.7 + pv[..., None] * 0.65), pill)
    wear = smooth(0.6, 0.85, fbm(r, 2.0, 3))
    a = mix(a, a * 1.18, wear * 0.6)
    a, _ = stains(r, a, None, [(rgb(176, 160, 134), 0.62, 0.8, 3), (rgb(140, 124, 104), 0.73, 0.8, 4)])
    h = wv * 0.0015 * (1 - wear * 0.6) + pill * 0.0008 + (fbm(r, 2.3, 3) - 0.5) * 0.008
    return out(a, h, 0.96)


# ---------------------------------------------------------------- paper & debris
def cardboard():
    r = rng('cardboard')
    x, y = grid()
    a = mottle(r, solid(rgb(160, 122, 82)), 0.09, 2.0, 3)
    a = grain(r, a, 0.08)
    fib = fbm(r, 0.8, 30, aniso=(4, 1))
    a *= (1 + (fib - 0.5) * 0.16)[..., None]
    flute = 0.5 + 0.5 * np.sin((x + (fbm(r, 1.8, 6) - 0.5) * 5) * 2 * np.pi / 16)
    a *= (1 + (flute - 0.5) * 0.09)[..., None]
    torn = smooth(0.74, 0.75, fbm(r, 1.9, 3) * 0.75 + fbm(r, 1.2, 25) * 0.25)
    a = mix(a, a * (0.75 + flute * 0.55)[..., None], torn)
    h = flute * 0.0005 + (fbm(r, 2.3, 3) - 0.5) * 0.006 - torn * 0.0015 + torn * (flute - 0.5) * 0.002
    # packing tape + faded print
    ty = np.abs((y + (fbm(r, 2, 4) - 0.5) * 6 - 300 + 512) % 1024 - 512)
    tape = 1 - smooth(46, 49, ty)
    a = mix(a, a * rgb(226, 196, 140) + 0.03, tape * 0.8)
    pr = Canvas()
    for bx, by in ((150, 520), (640, 700), (400, 90)):
        for i in range(5):
            xx = bx
            while xx < bx + 220 - i * 22:
                w = r.integers(8, 26)
                pr.poly([(xx, by + i * 30), (xx + w, by + i * 30), (xx + w, by + i * 30 + (18 if i == 0 else 9)),
                         (xx, by + i * 30 + (18 if i == 0 else 9))], 220)
                xx += w + 6
        pr.line([(bx - 20, by - 25), (bx + 250, by - 25), (bx + 250, by + 165), (bx - 20, by + 165), (bx - 20, by - 25)], 200, 4)
    p = pr.arr() * smooth(0.2, 0.7, fbm(r, 1.3, 20))
    a = mix(a, rgb(52, 42, 36), p * 0.7)
    a, _ = stains(r, a, None, [(rgb(186, 150, 116), 0.6, 0.85, 3), (rgb(130, 104, 84), 0.74, 0.8, 3)])
    a = mix(a, a * 0.6, cracks(r, 14, 2.2, 60, 0.4) * 0.6)
    return out(a, h, mix(0.9, 0.4, tape * 0.9))


def paper_litter():
    r = rng('paper_litter')
    d = dirt_layers(rng('paper_litter', 1))
    a, h = d['albedo'] * 0.85, d['height']
    rough = d['rough'].copy()
    font_rows = None
    height_now = h.copy()
    for i in range(130):
        cx, cy = r.random(2) * N
        w, ht = r.uniform(70, 210), r.uniform(80, 250)
        if r.random() < 0.35:
            w, ht = w * 0.45, ht * 0.4
        ang = r.uniform(0, 2 * np.pi)
        R = int(np.hypot(w, ht) / 2) + 14
        yy, xx = np.mgrid[-R:R, -R:R].astype(np.float32)
        ca, sa = np.cos(ang), np.sin(ang)
        u = xx * ca + yy * sa
        v = -xx * sa + yy * ca
        nz = fbm(r, 1.6, 4, shape=(2 * R, 2 * R))
        nz2 = fbm(r, 1.6, 4, shape=(2 * R, 2 * R))
        u = u + (nz - 0.5) * 16
        v = v + (nz2 - 0.5) * 16
        inside = np.minimum(w / 2 - np.abs(u), ht / 2 - np.abs(v))
        m = smooth(-1, 1, inside)
        kind = r.random()
        base = (rgb(196, 188, 168) if kind < 0.45 else rgb(182, 164, 126) if kind < 0.75 else
                rgb(214, 212, 204) if kind < 0.88 else [rgb(150, 62, 50), rgb(62, 92, 120), rgb(186, 150, 58)][r.integers(3)])
        base = base * r.uniform(0.7, 1.05)
        pc = np.ones((2 * R, 2 * R, 3), np.float32) * base
        line = np.floor((v + ht / 2) / 7)
        col = np.floor((u + w / 2) / (w / 2.01))
        word = np.sin(u * 0.55 + line * 17.3) + np.sin(u * 0.23 + line * 5.1)
        txt = ((v + ht / 2) % 7 < 3.2) & (np.abs(u) < w / 2 - 7) & (np.abs(v) < ht / 2 - 8) & (word > -0.7)
        txt &= ((u + w / 2) % (w / 2.01) > 6)
        headline = (v < -ht / 2 + 26) & (v > -ht / 2 + 9) & (np.abs(u) < w / 2 - 8) & (np.sin(u * 0.33) + np.sin(u * 0.9) > -1.1)
        photo = (np.abs(u + w * 0.18) < w * 0.25) & (np.abs(v - ht * 0.1) < ht * 0.18) & (r.random() < 0.4)
        txt &= ~photo & (v > -ht / 2 + 30)
        pc = mix(pc, rgb(58, 52, 46), (txt | headline).astype(np.float32) * 0.62)
        pc = mix(pc, pc * (0.25 + nz2[..., None] * 0.8), photo.astype(np.float32))
        fold = (nz - 0.5) * 0.5 + np.sign(u) * 0.05 + (nz2 - 0.5) * 0.3
        pc *= (1 + fold * 0.45)[..., None]
        pc = mix(pc, pc * rgb(150, 128, 96), smooth(0.5, 0.95, nz2) * r.random())
        rows = (np.arange(2 * R) + int(cy) - R) % N
        cols = (np.arange(2 * R) + int(cx) - R) % N
        ix = np.ix_(rows, cols)
        sh = ndimage.gaussian_filter(np.roll(m, (4, 3), (0, 1)), 4)
        a[ix] = a[ix] * (1 - 0.45 * sh * (1 - m))[..., None]
        a[ix] = mix(a[ix], pc, m)
        lvl = np.percentile(height_now[ix][m > 0.5], 70) if (m > 0.5).any() else 0
        height_now[ix] = mix(height_now[ix], lvl + 0.0012 + fold * 0.004, m)
        rough[ix] = mix(rough[ix], 0.82, m)
    a = grain(r, a, 0.07)
    a = mix(a, a * rgb(128, 112, 90), smooth(0.45, 0.9, fbm(r, 1.9, 3)) * 0.55)
    g, gv = speckle(r, 2200, 0.8, 5, 0.4)
    a = mix(a, mix(rgb(52, 40, 28), rgb(150, 134, 108), gv), g * 0.85)
    return out(a, height_now + g * 0.002, rough)


def stones(r, a, h, count, rmin, rmax, cols, hscale=0.45):
    """angular chunks, painter's order, lit faceted tops."""
    px = 1.5 / N
    for _ in range(count):
        cx, cy = r.random(2) * N
        s = rmin + (rmax - rmin) * r.random() ** 2.2
        R = int(s * 1.7) + 8
        yy, xx = np.mgrid[-R:R, -R:R].astype(np.float32)
        nv = r.integers(5, 9)
        angs = (np.arange(nv) + r.uniform(-0.35, 0.35, nv)) * 2 * np.pi / nv + r.uniform(0, 6)
        d = np.full(xx.shape, -1e9, np.float32)
        for t in angs:
            d = np.maximum(d, xx * np.cos(t) + yy * np.sin(t) - s * r.uniform(0.65, 1.15))
        if 2 * R >= 24:
            jit = fbm(r, 1.5, 3, shape=(2 * R, 2 * R))
            d = d + (jit - 0.5) * s * 0.35
        m = smooth(-1, 1, -d)
        if m.max() < 0.5:
            continue
        gx, gy = r.normal(0, 0.5, 2)
        bevel = np.clip(-d / (s * 0.4 + 1), 0, 1)
        top = (bevel * s * hscale + (xx * gx + yy * gy) * 0.18) * px
        col = cols[r.integers(len(cols))] * r.uniform(0.75, 1.2)
        rows = (np.arange(2 * R) + int(cy) - R) % N
        colsx = (np.arange(2 * R) + int(cx) - R) % N
        ix = np.ix_(rows, colsx)
        base = np.median(h[ix])
        nh = base + top
        vis = m * (nh >= h[ix] - 0.004)
        sh = ndimage.gaussian_filter(np.roll(m, (int(s * 0.25) + 2, int(s * 0.2) + 1), (0, 1)), s * 0.18 + 1.5)
        a[ix] = a[ix] * (1 - 0.5 * sh * (1 - vis))[..., None]
        facet = 1 + (gx * xx + gy * yy) / (R * 3) + (fbm(r, 1.2, 4, shape=(2 * R, 2 * R)) - 0.5) * 0.4
        a[ix] = mix(a[ix], col * facet[..., None], vis)
        h[ix] = mix(h[ix], np.maximum(h[ix], nh), vis)
    return a, h


def rubble():
    r = rng('rubble')
    a = mottle(r, solid(rgb(112, 100, 86)), 0.25, 1.6, 6)
    h = (fbm(r, 2.0, 3) - 0.5) * 0.03
    g, gv = speckle(r, 9000, 1, 7, 0.4)
    a = mix(a, mix(rgb(64, 52, 42), rgb(180, 166, 144), gv), g)
    h = h + g * 0.003
    cols = [rgb(150, 80, 56), rgb(128, 66, 50), rgb(162, 150, 132), rgb(178, 170, 154), rgb(124, 116, 104), rgb(186, 176, 156)]
    stones(r, a, h, 120, 24, 85, cols)
    stones(r, a, h, 650, 9, 30, cols)
    stones(r, a, h, 900, 4, 11, cols)
    a = grain(r, a, 0.16)
    dust = smooth(0.35, 0.85, fbm(r, 1.7, 4))
    a = mix(a, rgb(164, 150, 126), dust * 0.35)
    return out(a, h, 0.92 + 0.06 * fbm(r, 1.5, 8))


def dirt_layers(r):
    a = mottle(r, solid(rgb(96, 76, 54)), 0.28, 1.9, 3)
    a = mix(a, rgb(136, 116, 86), smooth(0.45, 0.8, fbm(r, 1.7, 5)))
    a = grain(r, a, 0.22)
    h = (fbm(r, 2.0, 4) - 0.5) * 0.02 + (fbm(r, 1.2, 40) - 0.5) * 0.004
    g, gv = speckle(r, 9000, 0.8, 5, 0.4)
    a = mix(a, mix(rgb(42, 32, 22), rgb(168, 148, 114), gv), g * 0.85)
    h = h + g * 0.0028
    stones(r, a, h, 160, 3, 14, [rgb(130, 118, 100), rgb(104, 92, 76), rgb(150, 138, 118), rgb(128, 74, 52)], 0.6)
    tw = Canvas()
    tv = Canvas()
    for _ in range(420):
        p = r.random(2) * N
        ang = r.uniform(0, 6.3)
        pts = [p]
        for k in range(3):
            ang += r.normal(0, 0.35)
            pts.append(pts[-1] + r.uniform(5, 14) * np.array([np.cos(ang), np.sin(ang)]))
        w = int(r.integers(1, 4))
        tw.line(pts, 255, w)
        tv.line(pts, int(r.integers(1, 255)), w)
    t = blur(tw.arr(), 0.6)
    a = mix(a, mix(rgb(56, 40, 24), rgb(182, 150, 92), tv.arr()), t * 0.85)
    h = h + t * 0.002
    return out(a, h, 0.93 + 0.05 * fbm(r, 1.5, 8))


def dirt():
    return dirt_layers(rng('dirt'))


def tile_dirty():
    r = rng('tile_dirty')
    x, y = grid()
    n = 8
    p = N / n
    wx = x + (fbm(r, 1.8, 6) - 0.5) * 3
    wy = y + (fbm(r, 1.8, 6) - 0.5) * 3
    bid = (np.floor(wy / p).astype(int) % n) * n + np.floor(wx / p).astype(int) % n
    lx, ly = wx % p, wy % p
    d = np.minimum(np.minimum(lx, p - lx), np.minimum(ly, p - ly)) - 2.4
    d = d - smooth(0.68, 0.8, fbm(r, 1.5, 14)) * 10
    face = smooth(-0.8, 1.2, d)
    missing = np.zeros(n * n)
    missing[r.choice(n * n, 4, replace=False)] = 1
    face = face * (1 - missing[bid])
    col = rgb(196, 196, 182) * r.uniform(0.86, 1.06, (n * n, 1)) * (1 + r.normal(0, 0.02, (n * n, 3)))
    a = mottle(r, col[bid].astype(np.float32), 0.05)
    craze = cracks(r, 260, 1.0, 20, 0.35)
    a = mix(a, a * 0.62, craze)
    cr = cracks(r, 20, 1.6, 40, 0.3)
    a = mix(a, a * 0.35, cr)
    grout = grain(r, mottle(r, solid(rgb(102, 92, 76)), 0.3, 1.5, 10), 0.25)
    mort = grain(r, mottle(r, solid(rgb(128, 114, 94)), 0.25, 1.4, 12), 0.3)
    grout = mix(grout, mort, missing[bid])
    a = mix(grout, a, face)
    grime = smooth(0.42, 0.9, fbm(r, 1.9, 3))
    a = mix(a, a * rgb(128, 110, 80), grime * 0.7)
    a = mix(a, a * rgb(140, 120, 90), (1 - smooth(1, 18, d)) * 0.5 * face)
    a = mix(a, a * rgb(150, 124, 90), drips(r, 70, 500) * 0.7)
    sp, sv = speckle(r, 1400, 0.8, 5, 0.6)
    a = mix(a, rgb(78, 62, 44), sp * sv * 0.85)
    ridge = np.abs(np.sin(wx * 0.11))
    hg = -0.003 + (fbm(r, 1.2, 40) - 0.5) * 0.002 + missing[bid] * ridge * 0.002
    hf = (0.002 + r.uniform(-0.0008, 0.0008, n * n)[bid] + smooth(0, 9, d) * 0.0008
          - cr * 0.0012 + (lx / p - 0.5) * r.normal(0, 0.0007, n * n)[bid])
    h = hg * (1 - face) + hf * face
    rough = mix(0.93, 0.14 + 0.5 * grime + 0.2 * fbm(r, 1.3, 20), face)
    return out(a, h, np.clip(rough, 0, 1))


def plastic():
    r = rng('plastic')
    a = mottle(r, solid(rgb(172, 172, 170)), 0.04, 2.0, 2)
    a = grain(r, a, 0.015)
    sc = Canvas()
    for _ in range(500):
        p = r.random(2) * N
        ang = r.uniform(0, 6.3)
        sc.line([p, p + r.uniform(4, 70) * np.array([np.cos(ang), np.sin(ang)])], int(r.integers(40, 200)), 1)
    s = sc.arr()
    a = mix(a, a * 1.25, s * 0.6)
    g = smooth(0.48, 0.9, fbm(r, 1.9, 3))
    a = mix(a, a * rgb(148, 134, 112), g * 0.6)
    sp, _ = speckle(r, 1800, 0.7, 4, 0.8)
    a = mix(a, rgb(104, 90, 68), sp * 0.55)
    h = (fbm(r, 2.3, 3) - 0.5) * 0.002 - s * 0.0001 + (fbm(r, 0.6, 100) - 0.5) * 0.00008
    return out(a, h, np.clip(0.32 + 0.4 * g + 0.2 * s + 0.1 * fbm(r, 1.5, 6), 0, 1))


def charred():
    r = rng('charred')
    f1, f2, cid = worley(r, 420, warp_amp=26, stretch=(1.0, 2.6))
    crack = 1 - smooth(1.0, 7.0, f2 - f1)
    a = mottle(r, solid(rgb(30, 27, 25)), 0.35, 1.7, 5)
    sheen = smooth(0.5, 0.85, fbm(r, 1.4, 10))
    a = mix(a, rgb(62, 60, 60), sheen * (1 - crack))
    a = mix(a, rgb(12, 10, 9), crack)
    ash = smooth(0.55, 0.85, fbm(r, 2.0, 3) * 0.7 + fbm(r, 1.1, 30) * 0.3)
    a = mix(a, grain(r, solid(rgb(150, 144, 136)), 0.3), ash * 0.75)
    brown = smooth(0.66, 0.85, fbm(r, 1.9, 3))
    a = mix(a, rgb(74, 46, 28), brown * 0.6 * (1 - ash))
    a = grain(r, a, 0.2)
    bulge = smooth(0, 16, f2 - f1)
    h = bulge * 0.006 - crack * 0.004 + (fbm(r, 1.2, 30) - 0.5) * 0.002
    rough = mix(mix(0.8, 0.45, sheen), 0.97, ash)
    return out(a, h, rough)


# ---------------------------------------------------------------- foliage
def leaf():
    r = rng('leaf')
    S = N * 2
    col = Image.new('RGB', (S, S), (62, 84, 30))
    al = Image.new('L', (S, S), 0)
    hi = Image.new('L', (S, S), 0)
    dc, da, dh = ImageDraw.Draw(col), ImageDraw.Draw(al), ImageDraw.Draw(hi)
    greens = [(66, 92, 30), (84, 108, 36), (52, 76, 26), (104, 118, 40), (138, 128, 44), (150, 104, 40), (74, 100, 34)]
    c = np.array([S / 2, S * 0.52])
    stems = []
    for i in range(13):
        ang = i / 13 * 6.283 + r.uniform(-0.2, 0.2)
        L = r.uniform(0.2, 0.36) * S
        pts = [c]
        for k in range(1, 9):
            ang += r.normal(0, 0.12)
            pts.append(pts[-1] + L / 8 * np.array([np.cos(ang), np.sin(ang)]))
        stems.append(pts)
        dc.line([tuple(p) for p in pts], fill=(70, 62, 30), width=9)
        da.line([tuple(p) for p in pts], fill=255, width=9)
    leaves = []
    for pts in stems:
        for k in range(2, 9):
            for side in (-1, 1):
                if r.random() < 0.85:
                    d = pts[k] - pts[k - 1]
                    ang = np.arctan2(d[1], d[0]) + (side * r.uniform(0.6, 1.3) if k < 8 else side * 0.2)
                    leaves.append((pts[k], ang, r.uniform(0.07, 0.125) * S * (1.1 - k * 0.035)))
    r.shuffle(leaves)
    for p, ang, L in leaves:
        f = np.array([np.cos(ang), np.sin(ang)])
        s = np.array([-f[1], f[0]])
        base = p + f * L * 0.12
        t = np.linspace(0, 1, 14)
        wid = L * 0.33 * np.sin(np.pi * t ** 0.75) * (1 + 0.1 * np.sin(t * 40))
        bend = r.normal(0, 0.12) * L * np.sin(np.pi * t)
        mid = base + np.outer(t * L, f) + np.outer(bend, s)
        left = mid + np.outer(wid, s)
        right = mid - np.outer(wid, s)
        g = np.array(greens[r.choice(7, p=[.22, .22, .18, .16, .09, .05, .08])]) * r.uniform(0.85, 1.2)
        for half, k in ((left, 1.08), (right, 0.88)):
            poly = [tuple(q) for q in half] + [tuple(q) for q in mid[::-1]]
            dc.polygon(poly, fill=tuple(int(v) for v in np.clip(g * k, 0, 255)))
            da.polygon(poly, fill=255)
            dh.polygon(poly, fill=int(r.integers(90, 200)))
        vc = tuple(int(v) for v in np.clip(g * 1.35 + 14, 0, 255))
        dc.line([tuple(p)] + [tuple(q) for q in mid[:-1]], fill=vc, width=4)
        for j in (3, 5, 7, 9):
            for half in (left, right):
                dc.line([tuple(mid[j]), tuple(mid[j] * 0.3 + half[j + 2] * 0.7)], fill=vc, width=2)
    col = np.asarray(col.resize((N, N), Image.LANCZOS)).astype(np.float32) / 255
    al = np.asarray(al.resize((N, N), Image.LANCZOS)).astype(np.float32) / 255
    hi = np.asarray(hi.resize((N, N), Image.LANCZOS)).astype(np.float32) / 255
    col = grain(r, mottle(r, col, 0.2, 1.6, 8), 0.1)
    sp, _ = speckle(r, 1500, 1, 6, 0.7)
    col = mix(col, rgb(96, 70, 30), sp * 0.6)
    return out(col, blur(hi, 2) * 0.004, 0.55 + 0.2 * fbm(r, 1.5, 8), alpha=al, ao=np.clip(0.55 + hi * 0.55, 0, 1))


# ---------------------------------------------------------------- exterior
def ground_exterior():
    r = rng('ground_exterior')
    d = dirt_layers(rng('ground_exterior', 1))
    a, h = d['albedo'], d['height'] * 2
    # cracked asphalt/concrete slabs showing through
    n = fbm(r, 2.1, 2) * 0.8 + fbm(r, 1.3, 20) * 0.2
    slab = smooth(0.54, 0.56, n)
    ca, ch = concrete_base(r, rgb(114, 108, 100), 900)
    ca = mix(ca, ca * 0.4, cracks(r, 40, 1.8, 40, 0.6))
    a = mix(a, ca, slab)
    h = mix(h, ch + 0.012, slab)
    weeds = smooth(0.56, 0.8, fbm(r, 1.9, 3)) * (1 - slab * 0.8)
    bl = Canvas()
    bv = Canvas()
    for _ in range(12000):
        p = r.random(2) * N
        if weeds[int(p[1]), int(p[0])] < r.random() * 0.8 + 0.05:
            continue
        ang = r.uniform(0, 6.3)
        q = p + r.uniform(5, 18) * np.array([np.cos(ang), np.sin(ang)])
        bl.line([p, q], 255, 2)
        bv.line([p, q], int(r.integers(1, 255)), 2)
    b = bl.arr()
    a = mix(a, mix(rgb(62, 74, 30), rgb(170, 146, 82), bv.arr()), b)
    h = h + b * 0.02
    g, gv = speckle(r, 1500, 1, 6, 0.4)
    a = mix(a, mix(rgb(60, 52, 42), rgb(180, 168, 148), gv), g)
    return out(a, h + g * 0.006, np.clip(0.92 - slab * 0.08, 0, 1))


def facade_exterior():
    r = rng('facade_exterior')
    x, y = grid()
    rows, cols = 80, 27
    ch, bw = N / rows, N / cols
    ri = np.floor(y / ch).astype(int) % rows
    u = x / bw + (ri % 2) * 0.5
    bid = ri * cols + np.floor(u).astype(int) % cols
    mort = ((y % ch) < 2.5) | (((u % 1) * bw) < 2.5)
    col = rgb(138, 84, 64) * r.uniform(0.75, 1.2, (rows * cols, 1))
    a = mottle(r, col[bid].astype(np.float32), 0.2, 1.8, 3)
    a = mix(a, rgb(150, 136, 118), mort.astype(np.float32) * 0.7)
    h = (~mort).astype(np.float32) * 0.008
    rough = np.full((N, N), 0.9, np.float32)
    rend = smooth(0.62, 0.63, fbm(r, 2.1, 2) * 0.8 + fbm(r, 1.3, 20) * 0.2)
    a = mix(a, grain(r, mottle(r, solid(rgb(172, 156, 128)), 0.14), 0.1), rend)
    h = h + rend * 0.008
    # 3 floors x 4 windows per 6 m tile
    cw, fh = N / 4, N / 3
    for j in range(3):
        for i in range(4):
            x0, y0 = int(i * cw + 62), int(j * fh + 82)
            x1, y1 = x0 + 132, y0 + 200
            sl = (slice(y0, y1), slice(x0, x1))
            a[y0 - 30:y0 - 4, x0 - 12:x1 + 12] = mottle(r, solid(rgb(160, 150, 134)), 0.15)[y0 - 30:y0 - 4, x0 - 12:x1 + 12]
            h[y0 - 30:y0 - 4, x0 - 12:x1 + 12] = 0.03
            a[y1:y1 + 16, x0 - 14:x1 + 14] = rgb(150, 142, 128)
            h[y1:y1 + 16, x0 - 14:x1 + 14] = 0.06
            a[sl] = rgb(22, 20, 19) * (1 + fbm(r, 1.5, 8)[sl][..., None])
            h[sl] = -0.08
            rough[sl] = 0.7
            kind = r.random()
            if kind < 0.3:  # boarded
                wd = mottle(r, solid(rgb(128, 104, 78)), 0.25, 1.6, 8)
                for b in range(5):
                    yy = y0 + b * 40 + r.integers(-4, 5)
                    s2 = (slice(max(y0, yy + 3), min(y1, yy + 39)), slice(x0, x1))
                    a[s2] = wd[s2] * r.uniform(0.7, 1.15)
                    h[s2] = -0.03
            else:
                a[y0:y1, x0 + 62:x0 + 70] = rgb(120, 112, 100)
                a[y0 + 70:y0 + 77, x0:x1] = rgb(120, 112, 100)
                h[y0:y1, x0 + 62:x0 + 70] = -0.04
                h[y0 + 70:y0 + 77, x0:x1] = -0.04
                for _ in range(5):
                    if r.random() < 0.6:
                        cv = Canvas()
                        cx = r.choice([x0 + 31, x0 + 101]) + r.integers(-18, 19)
                        cy = r.integers(y0 + 10, y1 - 10)
                        cv.poly(blob(r, cx, cy, r.uniform(14, 40), 6, 0.6), 255)
                        m = cv.arr()
                        m[:y0] = 0
                        m[y1:] = 0
                        m[:, :x0] = 0
                        m[:, x1:] = 0
                        a = mix(a, rgb(92, 102, 108), m * 0.7)
                        rough = mix(rough, 0.15, m)
            ye = min(N, y1 + 70)
            st = fbm(r, 1.2, 10, aniso=(1, 0.1))[y1 + 16:ye, x0:x1]
            a[y1 + 16:ye, x0:x1] *= (1 - 0.35 * st * np.linspace(1, 0, ye - y1 - 16)[:, None])[..., None]
    for j in range(3):  # string courses
        s = slice(int(j * fh), int(j * fh) + 14)
        a[s] = a[s] * 0.4 + rgb(160, 150, 132) * 0.6
        h[s] = 0.04
    a = mix(a, a * rgb(120, 110, 100), smooth(0.45, 0.9, fbm(r, 2.0, 2)) * 0.6)
    a = mix(a, a * rgb(110, 100, 86), drips(r, 90, 400) * 0.7)
    a = grain(r, a, 0.08)
    return out(a, h, rough)


FUNCS = {n: globals()[n] for n in ORDER}

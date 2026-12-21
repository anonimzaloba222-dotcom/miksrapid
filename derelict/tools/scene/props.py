"""Props, clutter, filth and vegetation."""
import math
import random
from mathutils import Vector, Matrix, noise
from geo import V, xform, fbm

TAU = 2 * math.pi
SMALL = {"no_lightmap_detail": True}


def inrect(rng, r):
    return rng.uniform(r[0], r[1]), rng.uniform(r[2], r[3])


# ------------------------------------------------------------------ debris
def mound(B, cx, cy, rx, ry, h, rng, z=0.0, n=120, mat="rubble", bricks=True):
    """Heap of rubble: displaced dome plus loose pieces on and around it."""
    seed = rng.uniform(0, 50)

    def height(x, y):
        d = math.hypot((x - cx) / rx, (y - cy) / ry)
        if d >= 1:
            return z - 0.01
        k = (1 - d) ** 1.1
        return z - 0.01 + max(0.0, h * k * (1 + 0.7 * fbm(x * 2.3 + seed, y * 2.3, 0)) + 0.05 * k * fbm(x * 9, y * 9, seed))

    def fn(u, v):
        a, r = u * TAU, v
        rr = r * (1 + 0.25 * fbm(math.cos(a) * 2 + seed, math.sin(a) * 2, 0) * r)
        x, y = cx + math.cos(a) * rx * rr, cy + math.sin(a) * ry * rr
        return (x, y, height(x, y))
    B.grid(mat, 36, 12, fn, smooth=False, flip=True)
    for _ in range(n):
        a, r = rng.uniform(0, TAU), rng.random() ** 0.6 * 1.45
        x, y = cx + math.cos(a) * rx * r, cy + math.sin(a) * ry * r
        zz = max(height(x, y), z)
        k = rng.random()
        if bricks and k < 0.45:
            L = rng.choice((0.215, 0.215, 0.11, 0.16))
            B.bbox("brick_red", (L, 0.1, 0.065), xform((x, y, zz + .03), rng.uniform(0, TAU), rng.uniform(-.6, .6), rng.uniform(-.5, .5)), bev=.008, jit=.009, rng=rng)
        elif k < 0.85:
            s = rng.uniform(.04, .2) * (1.3 - min(r, 1) * .6)
            B.chunk(rng.choice(("rubble", "plaster_dirty", "concrete_wall", "plaster_peeling")),
                    (s, s * rng.uniform(.6, 1.3), s * rng.uniform(.25, .7)), (x, y, zz + s * .15), rng)
        else:
            s = rng.uniform(.3, .9)
            B.bbox("wood_planks", (s, rng.uniform(.04, .12), .022),
                   xform((x, y, zz + .06), rng.uniform(0, TAU), rng.uniform(-.3, .3), rng.uniform(-.35, .35)), bev=.004, jit=.008, rng=rng)
    return height


def scatter_debris(B, rect, n, rng, z=0.0, smin=.02, smax=.1, mats=("rubble", "plaster_dirty", "brick_red", "concrete_floor"), edge_bias=False):
    for _ in range(n):
        x, y = inrect(rng, rect)
        if edge_bias:
            side = rng.randrange(4)
            d = rng.random() ** 3
            if side < 2:
                x = rect[side] + (rect[1 - side] - rect[side]) * d * .4
            else:
                y = rect[side] + (rect[5 - side] - rect[side]) * d * .4
        s = smin + (smax - smin) * rng.random() ** 2.5
        B.chunk(rng.choice(mats), (s, s * rng.uniform(.5, 1.5), s * rng.uniform(.2, .6)), (x, y, z + s * .12), rng, tilt=.3, **SMALL)


def bricks_loose(B, rect, n, rng, z=0.0):
    for _ in range(n):
        x, y = inrect(rng, rect)
        flat = rng.random() < .8
        B.bbox("brick_red", (rng.choice((.215, .215, .12)), .1, .065),
               xform((x, y, z + (.033 if flat else .055)), rng.uniform(0, TAU), 0 if flat else 1.57, rng.uniform(-.1, .1)),
               bev=.008, jit=.007, rng=rng)


def plank(B, a, b, w, t, rng, mat="wood_planks", splinter=True):
    a, b = V(a), V(b)
    d = b - a
    L = d.length
    q = d.to_track_quat('X', 'Z').to_matrix().to_4x4()
    m = Matrix.Translation((a + b) / 2) @ q @ Matrix.Rotation(rng.uniform(-.2, .2), 4, 'X')
    B.bbox(mat, (L, w, t), m, bev=.004, jit=.004, rng=rng)
    if splinter:
        for _ in range(3):
            yy = rng.uniform(-w / 3, w / 3)
            l = rng.uniform(.04, .16)
            B.add(mat, [(L / 2 - .01, yy - w * .12, t * .3), (L / 2 - .01, yy + w * .12, t * .3), (L / 2 + l, yy, 0),
                        (L / 2 - .01, yy, -t * .4)], [(0, 2, 1), (0, 3, 2), (1, 2, 3)], m=m)


def planks_scatter(B, rect, n, rng, z=0.0):
    for _ in range(n):
        x, y = inrect(rng, rect)
        a, L = rng.uniform(0, TAU), rng.uniform(.35, 1.5)
        h = z + rng.uniform(.015, .04)
        plank(B, (x, y, h), (x + math.cos(a) * L, y + math.sin(a) * L, h + rng.uniform(0, .05)),
              rng.uniform(.05, .14), .022, rng)


def pallet(B, m, rng, broken=0.15):
    for i in range(7):
        if rng.random() > broken:
            B.bbox("wood_planks", (1.2, .1, .02), m @ xform((0, -.35 + i * .1167, .134), rng.uniform(-.015, .015)), bev=.004, jit=.003, rng=rng)
    for x in (-.55, 0, .55):
        for y in (-.35, 0, .35):
            B.bbox("wood_planks", (.1, .1, .08), m @ xform((x, y, .083)), bev=.004, jit=.003, rng=rng)
    for y in (-.35, 0, .35):
        B.bbox("wood_planks", (1.2, .1, .022), m @ xform((0, y, .012)), bev=.004, jit=.003, rng=rng)


def paper(B, x, y, z, rng, w=.21, h=.3, mat="paper_litter"):
    seed, a = rng.uniform(0, 40), rng.uniform(0, TAU)
    c, s = math.cos(a), math.sin(a)
    curl = rng.uniform(.004, .035)

    def fn(u, v):
        lx, ly = (u - .5) * w, (v - .5) * h
        zz = max(0.0, fbm(u * 2.2 + seed, v * 2.2, 0, 3)) * curl * 2 + (u - .5) ** 2 * curl
        return (x + lx * c - ly * s, y + lx * s + ly * c, z + .004 + zz)
    B.grid(mat, 3, 3, fn, smooth=False, **SMALL)


def litter(B, rect, n, rng, z=0.0):
    last = (rect[0], rect[2])
    for _ in range(n):
        x, y = inrect(rng, rect)
        if _ % 3:  # litter drifts into clumps
            x, y = min(max(last[0] + rng.gauss(0, .22), rect[0]), rect[1]), min(max(last[1] + rng.gauss(0, .22), rect[2]), rect[3])
        last = (x, y)
        k = rng.random()
        if k < .7:
            s = rng.uniform(.35, 1.0)
            paper(B, x, y, z, rng, .2 * s, .28 * s, mat=rng.choice(("paper_litter", "paper_litter#b3a58a", "paper_litter#8f8572")))
        elif k < .9:
            paper(B, x, y, z, rng, rng.uniform(.2, .55), rng.uniform(.2, .5), mat="cardboard")
        else:  # crumpled ball / wrapper
            s = rng.uniform(.035, .08)
            B.chunk(rng.choice(("paper_litter", "plastic#8a2b22", "plastic#2b5a8a", "plastic#c9c6bb")), (s, s, s * .7), (x, y, z + s * .3), rng, **SMALL)


def butts(B, cx, cy, r, n, rng, z=0.0):
    for _ in range(n):
        a, d = rng.uniform(0, TAU), abs(rng.gauss(0, r * .5))
        p = V((cx + math.cos(a) * d, cy + math.sin(a) * d, z + .006))
        q = rng.uniform(0, TAU)
        e = V((math.cos(q), math.sin(q), 0))
        B.tube("plastic#d8d2c4", [p, p + e * .045], .0045, seg=4, **SMALL)
        B.tube("plastic#b07a3c", [p + e * .045, p + e * .07], .0047, seg=4, **SMALL)


def floor_glass(B, rect, n, rng, z=0.0):
    for _ in range(n):
        x, y = inrect(rng, rect)
        s = rng.uniform(.015, .09)
        a = rng.uniform(0, TAU)
        pts = [(x + math.cos(a + k * 2.1 + rng.uniform(-.6, .6)) * s * rng.uniform(.3, 1),
                y + math.sin(a + k * 2.1 + rng.uniform(-.6, .6)) * s * rng.uniform(.3, 1), z + rng.uniform(.004, .014)) for k in range(3)]
        e1, e2 = V(pts[1]) - V(pts[0]), V(pts[2]) - V(pts[0])
        if e1.cross(e2).z < 0:
            pts.reverse()
        B.add("plastic#c8d2cc", pts, [(0, 1, 2)], glass=True)


def dirt_patches(B, rect, n, rng, z=0.0, rmin=.2, rmax=.9, mat="dirt"):
    for i in range(n):
        x, y = inrect(rng, rect)
        r = rng.uniform(rmin, rmax)
        seed = rng.uniform(0, 30)
        m = 24
        pts = []
        for k in range(m):
            a = TAU * k / m
            rr = r * (1 + .55 * fbm(math.cos(a) * 1.7 + seed, math.sin(a) * 1.7, 0) + .3 * fbm(math.cos(a) * 5 + seed, math.sin(a) * 5, 0))
            px = min(max(x + math.cos(a) * rr, rect[0]), rect[1])
            py = min(max(y + math.sin(a) * rr, rect[2]), rect[3])
            pts.append((px, py, z + .002))
        top = (x, y, z + .006 + .0005 * (i % 9))
        B.add(mat, pts + [top], [(k, (k + 1) % m, m) for k in range(m)])


# ------------------------------------------------------------------ vegetation
def leaf_uv(rng):
    return ((0, 0), (1, 0), (1, 1), (0, 1))


def dead_leaves(B, rect, n, rng, z=0.0, clumps=None):
    for _ in range(n):
        x, y = inrect(rng, rect)
        if clumps and rng.random() < .7:
            cx, cy, r = rng.choice(clumps)
            x = min(max(cx + rng.gauss(0, r), rect[0]), rect[1])
            y = min(max(cy + rng.gauss(0, r), rect[2]), rect[3])
        B.card("leaf#8a5a2c", (x, y, z + rng.uniform(.01, .025)), rng.uniform(.07, .14),
               (rng.uniform(-.25, .25), rng.uniform(-.25, .25), 1), rng.uniform(0, TAU), bend=.12)


def weeds(B, x, y, r, n, rng, z=0.0, h=.35):
    for _ in range(n):
        a, d = rng.uniform(0, TAU), rng.random() * r
        p = V((x + math.cos(a) * d, y + math.sin(a) * d, z))
        hh = h * rng.uniform(.3, 1) * (1 - d / r * .5)
        top = p + V((rng.uniform(-.08, .08), rng.uniform(-.08, .08), hh))
        B.tube("leaf#5c6a30", [p, p.lerp(top, .5) + V((.02, .01, .02)), top], .004, seg=3, caps=False, cutout=False, keep=False) if False else \
            B.tube("wood_planks#4a5228", [p, p.lerp(top, .5) + V((.02, .01, .02)), top], .004, seg=3, caps=False, **SMALL)
        for k in range(3):
            t = 1 - k * .28
            B.card("leaf", p.lerp(top, t), rng.uniform(.07, .16) * (1.2 - t * .4),
                   (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(.3, 1)), rng.uniform(0, TAU))


def ivy(B, start, normal, along, rng, length=2.0, vines=5, leaves=70, hang=True):
    """Vines creeping down (or up) a wall from start; normal points into the room."""
    n, u = V(normal).normalized(), V(along).normalized()
    for _ in range(vines):
        p = V(start) + u * rng.uniform(-.5, .5) + n * .035
        pts = [p]
        L = length * rng.uniform(.4, 1)
        steps = 10
        for k in range(steps):
            p = p + V((0, 0, (-1 if hang else 1) * L / steps)) + u * rng.uniform(-.14, .14) + n * rng.uniform(-.01, .012)
            p.z = max(p.z, .02)
            pts.append(p)
        B.tube("wood_planks#3c3020", pts, [.009 * (1 - k / (steps + 1)) + .002 for k in range(len(pts))], seg=3, caps=False)
        for _ in range(leaves // 1):
            k = rng.randrange(len(pts) - 1)
            q = pts[k].lerp(pts[k + 1], rng.random()) + u * rng.uniform(-.1, .1) + n * rng.uniform(.0, .07) + V((0, 0, rng.uniform(-.08, .08)))
            B.card("leaf", q, rng.uniform(.06, .14), n + V((rng.uniform(-.7, .7), rng.uniform(-.7, .7), rng.uniform(-.2, .9))), rng.uniform(0, TAU))


# ------------------------------------------------------------------ services
def pipe(B, pts, r, mat="rust_metal", brackets=0.0, seg=8):
    out = [V(pts[0])]
    for i in range(1, len(pts) - 1):  # elbows
        a, b, c = V(pts[i - 1]), V(pts[i]), V(pts[i + 1])
        d1, d2 = (a - b).normalized(), (c - b).normalized()
        k = r * 3
        p0, p1 = b + d1 * k, b + d2 * k
        out += [p0, p0.lerp(b, .6).lerp(b.lerp(p1, .6), .3), p1.lerp(b, .6).lerp(b.lerp(p0, .6), .3), p1]
        B.tube(mat, [p0 + d1 * .03, p0 - d1 * .01], r * 1.35, seg=seg)
        B.tube(mat, [p1 + d2 * .03, p1 - d2 * .01], r * 1.35, seg=seg)
    out.append(V(pts[-1]))
    B.tube(mat, out, r, seg=seg)
    if brackets:
        for a, b in zip(pts, pts[1:]):
            a, b = V(a), V(b)
            L = (b - a).length
            d = (b - a) / L
            k = brackets / 2
            while k < L:
                p = a + d * k
                B.tube("rust_metal", [p - d * .02, p + d * .02], r * 1.3, seg=seg)
                k += brackets


def cable(B, a, b, sag, rng, r=.006, mat="plastic#151515"):
    a, b = V(a), V(b)
    pts = []
    for k in range(13):
        t = k / 12
        p = a.lerp(b, t)
        p.z -= sag * 4 * t * (1 - t)
        p += V((rng.uniform(-.008, .008), rng.uniform(-.008, .008), 0))
        pts.append(p)
    B.tube(mat, pts, r, seg=4, **SMALL)


def radiator(B, m, n=14):
    w = n * .065
    for i in range(n):
        x = -w / 2 + i * .065 + .032
        for y in (-.035, .035):
            B.tube("painted_metal#b9b29a", [(x, y, .12), (x, y, .72)], .016, seg=6, m=m)
        B.bbox("painted_metal#b9b29a", (.048, .1, .07), m @ xform((x, 0, .13)), bev=.02)
        B.bbox("painted_metal#b9b29a", (.048, .1, .07), m @ xform((x, 0, .71)), bev=.02)
    for z in (.13, .71):
        B.tube("rust_metal", [(-w / 2 - .06, 0, z), (w / 2 + .06, 0, z)], .018, m=m)
    for x in (-w / 2 + .08, w / 2 - .08):
        B.tube("rust_metal", [(x, 0, 0), (x, 0, .1)], .015, m=m)


def trolley(B, m):
    mt = "rust_metal"

    def t(pts, r=.006):
        B.tube(mt, pts, r, seg=4, m=m, smooth=False)
    lo = [(-.3, -.22, .45), (.38, -.18, .48), (.38, .18, .48), (-.3, .22, .45)]
    hi = [(-.42, -.28, .9), (.48, -.24, .9), (.48, .24, .9), (-.42, .28, .9)]
    for ring, r in ((lo, .008), (hi, .014)):
        t([*ring, ring[0]], r)
    for k in range(4):
        a, b = V(lo[k]), V(lo[(k + 1) % 4])
        c, d = V(hi[k]), V(hi[(k + 1) % 4])
        for i in range(9):
            t([a.lerp(b, i / 9), c.lerp(d, i / 9)], .004)
        t([a.lerp(c, .5), b.lerp(d, .5)], .004)
    for i in range(8):
        y = -.2 + i * .057
        t([(-.3, y, .45), (.38, y * .85, .48)], .004)
    for y in (-.22, .22):
        t([(-.42, y * 1.27, .9), (-.52, y * 1.2, 1.05)], .012)
        t([(-.3, y, .45), (-.34, y, .12), (.34, y * .85, .12), (.38, y * .82, .48)], .012)
        for x in (-.34, .34):
            B.tube("plastic#181818", [(x, y - .022, .065), (x, y + .022, .065)], .062, seg=10, m=m)
    B.tube("plastic#a3271e", [(-.52, -.27, 1.05), (-.52, .27, 1.05)], .018, seg=8, m=m)


# ------------------------------------------------------------------ containers & small items
def barrel(B, m, rng, mat="rust_metal", burnt=True):
    prof = [(.27, 0), (.29, .03), (.285, .26), (.3, .29), (.285, .32), (.285, .56), (.3, .59), (.285, .62), (.285, .85), (.295, .9),
            (.275, .9), (.27, .72)]
    B.lathe(mat, prof, m=m, seg=20, caps=False)
    B.lathe("charred", [(.001, 0.02), (.27, .02)], m=m, seg=20, caps=False)
    B.lathe("charred", [(.272, .66), (.16, .7), (.001, .74)], m=m, seg=20, caps=False, smooth=False)
    if burnt:
        for _ in range(9):
            a = rng.uniform(0, TAU)
            p = V((math.cos(a) * .12, math.sin(a) * .12, .7))
            q = V((-math.cos(a) * rng.uniform(.1, .26), -math.sin(a) * rng.uniform(.1, .26), rng.uniform(.82, 1.12)))
            B.tube("charred", [p, q], [.03, .018], seg=5, m=m, smooth=False)


def bucket(B, pos, rng, mat="plastic#8c8f8a", tipped=False):
    m = xform(pos, rng.uniform(0, TAU))
    if tipped:
        m = m @ xform((0, 0, .15), 0, 0, 1.57)
    B.lathe(mat, [(.11, 0), (.15, .3), (.158, .31), (.14, .305), (.108, .02), (.001, .02)], m=m, seg=14, caps=False)
    B.tube("rust_metal", [(-.15, 0, .28), (-.11, .08, .35), (0, .12, .37), (.11, .08, .35), (.15, 0, .28)], .004, seg=4, m=m)


def bottle(B, pos, rng, lying=False):
    mat = rng.choice(("plastic#2f4a22", "plastic#4a2c12", "plastic#2f4a22", "plastic#7d8c86"))
    m = xform(pos, rng.uniform(0, TAU))
    if lying:
        m = m @ xform((0, 0, .038), 0, 0, 1.5708)
    B.lathe(mat, [(.03, 0), (.038, .006), (.038, .17), (.032, .2), (.015, .235), (.014, .29), (.017, .292), (.017, .305)], m=m, seg=8, **SMALL)
    B.lathe("paper_litter", [(.0388, .06), (.0388, .14)], m=m, seg=8, caps=False, **SMALL)


def can(B, pos, rng, lying=False):
    mat = rng.choice(("painted_metal#a8322a", "painted_metal#c7c9c4", "painted_metal#2c4f86", "painted_metal#c8a233", "rust_metal"))
    m = xform(pos, rng.uniform(0, TAU))
    if lying:
        m = m @ xform((0, 0, .033), 0, 0, 1.5708)
    B.lathe(mat, [(.026, 0), (.033, .008), (.033, .11), (.027, .122), (.022, .118)], m=m, seg=8, **SMALL)


def bottles_cans(B, rect, n, rng, z=0.0, lying=.6):
    for _ in range(n):
        x, y = inrect(rng, rect)
        (bottle if rng.random() < .45 else can)(B, (x, y, z), rng, lying=rng.random() < lying)


def candle(B, pos, rng, h=None):
    h = h or rng.uniform(.03, .16)
    m = xform(pos)
    B.lathe("plastic#e6dcc0", [(.034, 0), (.03, .008), (.019, .02), (.019, h), (.012, h + .004), (.001, h - .004)], m=m, seg=9, **SMALL)
    B.tube("charred", [(0, 0, h - .004), (.003, 0, h + .012)], .0015, seg=3, m=m, **SMALL)


def cbox(B, mat, size, m):
    B.box(mat, tuple(-a / 2 for a in size), tuple(a / 2 for a in size), m=m)


def milk_crate(B, m, mat="plastic#2f5c9a"):
    w, d, h, t = .34, .34, .28, .018
    for x in (-w / 2, w / 2):
        for y in (-d / 2, d / 2):
            cbox(B, mat, (.03, .03, h), m @ xform((x, y, h / 2)))
    for z in (.012, .1, .19, h - .012):
        for y in (-d / 2, d / 2):
            cbox(B, mat, (w, t, .03), m @ xform((0, y, z)))
        for x in (-w / 2, w / 2):
            cbox(B, mat, (t, d, .03), m @ xform((x, 0, z)))
    for k in range(1, 4):
        v = -w / 2 + k * w / 4
        for y in (-d / 2, d / 2):
            cbox(B, mat, (.018, t, h), m @ xform((v, y, h / 2)))
        for x in (-w / 2, w / 2):
            cbox(B, mat, (t, .018, h), m @ xform((x, v, h / 2)))
        cbox(B, mat, (w, .025, .015), m @ xform((0, v, .01)))


def camp_stove(B, m):
    B.lathe("painted_metal#2e5d4a", [(.075, 0), (.09, .02), (.09, .1), (.06, .14), (.03, .15), (.03, .17)], m=m, seg=16)
    B.lathe("rust_metal", [(.02, .17), (.055, .185), (.055, .2), (.03, .205)], m=m, seg=16)
    for k in range(3):
        a = TAU * k / 3
        c, s = math.cos(a), math.sin(a)
        B.tube("rust_metal", [(c * .03, s * .03, .19), (c * .11, s * .11, .215), (c * .11, s * .11, .235)], .004, seg=4, m=m)
    B.lathe("painted_metal#8d9090", [(.075, .236), (.085, .24), (.085, .34), (.09, .345), (.08, .342), (.075, .25), (.001, .25)], m=m, seg=16, caps=False)
    B.tube("plastic#141414", [(.085, 0, .32), (.19, 0, .33)], .01, m=m)


def shoe(B, m, rng, tint="#3a3128"):
    mat = "fabric_nylon" + tint

    def fn(u, v):
        a = u * TAU
        L = v
        x = (L - .5) * .28
        wdt = .052 * math.sin(math.pi * (.08 + .86 * L)) ** .45
        top = .12 - .075 * min(1, max(0, (L - .35) / .35))
        y = math.cos(a) * wdt
        z = .02 + max(0.0, math.sin(a)) * top * (.6 if L > .97 or L < .02 else 1) - max(0.0, -math.sin(a)) * .006
        return (x, y, z)
    B.grid(mat, 12, 10, fn, m=m)
    B.lathe("plastic#b8b2a4", [(.052, 0), (.055, .018), (.05, .024)], m=m @ Matrix.Scale(2.6, 4, (1, 0, 0)), seg=14)
    B.lathe("charred", [(.038, .118), (.001, .1)], m=m @ xform((-.075, 0, 0)), seg=10, caps=False)


def backpack(B, m, rng, tint="#4a5230"):
    mat = "fabric_nylon" + tint
    soft_box(B, mat, (.34, .22, .46), m @ xform((0, 0, .23)), rng, round=.11, wr=.018)
    soft_box(B, mat, (.26, .09, .22), m @ xform((0, -.13, .16)), rng, round=.04, wr=.012)
    for x in (-.09, .09):
        B.tube("fabric_nylon#202020", [(x, .1, .42), (x, .2, .3), (x * 1.3, .2, .1), (x * 1.4, .09, .05)], .016, seg=5, m=m)


def cardboard_box(B, m, size, rng, open_=True):
    w, d, h = size
    t = .008
    for sx, sy, px, py in ((w, t, 0, -d / 2), (w, t, 0, d / 2), (t, d, -w / 2, 0), (t, d, w / 2, 0)):
        B.bbox("cardboard", (sx, sy, h), m @ xform((px, py, h / 2)), bev=.003, jit=.008, rng=rng)
    B.bbox("cardboard", (w, d, t), m @ xform((0, 0, t)), bev=.002)
    if open_:
        for px, py, sx, sy, ax, sg in ((0, -d / 2, w, d * .45, 'X', 1), (0, d / 2, w, d * .45, 'X', -1),
                                       (-w / 2, 0, w * .45, d, 'Y', -1), (w / 2, 0, w * .45, d, 'Y', 1)):
            ang = rng.uniform(.3, 1.3)  # flaps folded outwards
            L = sy if ax == 'X' else sx
            piv = m @ Matrix.Translation((px, py, h))
            rot = Matrix.Rotation(sg * ang if ax == 'X' else sg * ang, 4, ax)
            off = (0, -sg * L / 2, 0) if ax == 'X' else (sg * L / 2, 0, 0)
            B.bbox("cardboard", (sx if ax == 'X' else L, L if ax == 'X' else sy, t), piv @ rot @ Matrix.Translation(off), bev=.002, jit=.006, rng=rng)


# ------------------------------------------------------------------ soft things
def soft_box(B, mat, size, m, rng, round=.05, n=10, wr=.008, sag=0.0, smooth=True):
    """Rounded, wrinkled box (mattress, cushion)."""
    hx, hy, hz = (s / 2 for s in size)
    r = min(round, hx, hy, hz)
    seed = rng.uniform(0, 30)

    def shape(p):
        c = V((max(-hx + r, min(hx - r, p.x)), max(-hy + r, min(hy - r, p.y)), max(-hz + r, min(hz - r, p.z))))
        d = p - c
        q = c + d.normalized() * r if d.length > 1e-6 else p.copy()
        nn = d.normalized() if d.length > 1e-6 else V((0, 0, 1))
        q += nn * (wr * noise.fractal((q.x * 7 + seed, q.y * 7, q.z * 7), 1, 2, 3))
        if sag:
            k = max(0, 1 - (q.x / hx) ** 2) * max(0, 1 - (q.y / hy) ** 2)
            if q.z > 0:
                q.z -= sag * k
        return q
    verts, faces = [], []
    for ax in range(3):
        for s in (-1, 1):
            a1, a2 = (ax + 1) % 3, (ax + 2) % 3
            h = (hx, hy, hz)
            n1 = max(3, int(n * min(1.6, h[a1] / max(hx, hy, hz) + .3)))
            n2 = max(3, int(n * min(1.6, h[a2] / max(hx, hy, hz) + .3)))
            base = len(verts)

            def coords(k, cnt, half):
                # cluster samples around rounded edges
                inner = half - r
                seg = [-half, -inner - r * .7, -inner] + [-inner + 2 * inner * i / cnt for i in range(1, cnt)] + [inner, inner + r * .7, half]
                return seg
            c1, c2 = coords(0, n1, h[a1]), coords(0, n2, h[a2])
            for q2 in c2:
                for q1 in c1:
                    p = V((0, 0, 0))
                    p[ax], p[a1], p[a2] = s * h[ax], q1, q2
                    verts.append(shape(p))
            w = len(c1)
            for j in range(len(c2) - 1):
                for i in range(w - 1):
                    f = (base + j * w + i, base + j * w + i + 1, base + (j + 1) * w + i + 1, base + (j + 1) * w + i)
                    faces.append(f if s > 0 else f[::-1])
    B.add(mat, verts, faces, m=m, smooth=smooth)


def cloth(B, mat, cx, cy, w, d, rz, support, rng, nx=44, ny=36, fold=.045, thick=.012):
    """Rumpled sheet draped over support(x,y)->z. Folds from stretched ridged noise."""
    c, s = math.cos(rz), math.sin(rz)
    seed = rng.uniform(0, 40)

    def fn(u, v):
        lx, ly = (u - .5) * w, (v - .5) * d
        # bunching: pull points together
        lx += .09 * fbm(lx * 1.6 + seed, ly * 1.6, 1.0) * w * .6
        ly += .09 * fbm(lx * 1.6, ly * 1.6 + seed, 5.0) * d * .6
        x, y = cx + lx * c - ly * s, cy + lx * s + ly * c
        ridg = (1 - abs(noise.noise((lx * 2.2 + seed, ly * 6.0, 0)))) ** 4
        ridg2 = (1 - abs(noise.noise((lx * 6.0, ly * 2.6 + seed, 3)))) ** 4
        z = max(support(x + a, y + b) for a in (-.05, 0, .05) for b in (-.05, 0, .05))
        z += .008 + thick + fold * (ridg * .9 + ridg2 * .5) + fold * .5 * max(0, fbm(lx * 3 + seed, ly * 3, 2))
        return (x, y, z)
    B.grid(mat, int(nx * .8), int(ny * .8), fn, thick=thick)


def sleeping_bag(B, m, rng, tint="#8a3b2a"):
    mat = "fabric_nylon" + tint
    seed = rng.uniform(0, 9)

    def fn(u, v):
        x = (u - .5) * 1.9
        half = .36 * (.55 + .45 * min(1, u * 1.8)) * (1 if .02 < u < .98 else .5)
        a = (v - .5) * 2
        y = a * half + .07 * fbm(x * 1.5 + seed, a, 0)
        puff = math.sqrt(max(0, 1 - a ** 4))
        quilt = .8 + .2 * abs(math.sin(x * 11))
        z = .012 + puff * .11 * quilt * (.6 + .5 * max(0, fbm(x * 2 + seed, y * 3, 1) + .4)) + .025 * fbm(x * 6, y * 6, seed) * puff
        return (x, y, z)
    B.grid(mat, 48, 16, fn, m=m)
    B.grid("fabric_nylon#b8a98e", 14, 10, lambda u, v: (.6 + u * .34 - .12 * v, -.3 + v * .55, .125 + .02 * fbm(u * 3, v * 3, seed) + (1 - u) * .03), m=m, thick=.012)


def curtain(B, mat, top_a, top_b, bottom_z, normal, rng, holes=True):
    a, b, n = V(top_a), V(top_b), V(normal).normalized()
    seed = rng.uniform(0, 30)
    nx, ny = 38, 18

    def fn(u, v):  # v=0 bottom
        p = a.lerp(b, u)
        drop = p.z - bottom_z
        z = bottom_z + drop * v + (1 - v) * .12 * fbm(u * 5 + seed, 0, 0) - math.sin(u * math.pi * 5) ** 2 * .04 * v ** 6
        fold = math.sin(u * 30 + 3 * fbm(u * 4 + seed, v, 0)) * (.035 + .045 * (1 - v)) + .05 * fbm(u * 6, v * 2 + seed, 0)
        q = V((p.x, p.y, z)) + n * fold
        return q
    B.grid(mat, nx, ny, fn)
    B.grid(mat, nx, ny, lambda u, v: fn(u, v) - n * .006, flip=True)
    B.tube("rust_metal", [a + V((0, 0, .02)) - (b - a) * .05, b + V((0, 0, .02)) + (b - a) * .05], .012)


def clothes_pile(B, x, y, z, rng, n=4, r=.45):
    tints = ("#4b5668", "#6b2f2a", "#57534a", "#2d2f33", "#8b8272", "#3f5142")
    for i in range(n):
        cx, cy = x + rng.uniform(-r, r) * .6, y + rng.uniform(-r, r) * .6
        sx, sy = rng.uniform(.18, .34), rng.uniform(.15, .3)
        base = z + i * .025

        def sup(px, py, cx=cx, cy=cy, base=base):
            k = max(0, 1 - ((px - cx) / .3) ** 2 - ((py - cy) / .3) ** 2)
            return base + .07 * k
        cloth(B, "fabric_nylon" + rng.choice(tints), cx, cy, sx * 2, sy * 2, rng.uniform(0, TAU), sup, rng, nx=16, ny=14, fold=.045)


def sofa(B, m, rng):
    mat = "fabric_sofa#6e5338"
    for x in (-.85, .85):
        for y in (-.35, .35):
            B.bbox("wood_planks#2c2018", (.08, .08, .08), m @ xform((x, y, .04)))
    soft_box(B, mat, (1.9, .85, .24), m @ xform((0, 0, .2)), rng, round=.05, wr=.01)
    soft_box(B, mat, (1.9, .26, .62), m @ xform((0, .33, .6), 0, -.14), rng, round=.11, wr=.02)
    for x in (-.93, .93):
        soft_box(B, mat, (.22, .85, .4), m @ xform((x, 0, .47)), rng, round=.1, wr=.018)
    for x, sag in ((-.42, .05), (.42, .09)):
        soft_box(B, mat, (.8, .62, .17), m @ xform((x + rng.uniform(-.02, .02), -.08, .4), rng.uniform(-.05, .05)), rng, round=.07, wr=.018, sag=sag)
    soft_box(B, mat, (.78, .2, .4), m @ xform((-.42, .17, .66), .05, -.25), rng, round=.09, wr=.02)
    # torn stuffing
    for x, y, z, r in ((.5, -.2, .47, .1), (.35, .2, .78, .08), (-.95, -.3, .66, .06)):
        for _ in range(14):
            s = rng.uniform(.015, .055)
            B.chunk("plaster_dirty#d9c48a", (s, s, s * .7), tuple(m @ V((x + rng.gauss(0, r * .5), y + rng.gauss(0, r * .4), z))), rng)


def chair(B, m, rng, mat="wood_planks#6a4a2c"):
    for x in (-.19, .19):
        B.bbox(mat, (.04, .04, .45), m @ xform((x, -.19, .225)), bev=.008)
        B.bbox(mat, (.04, .04, .92), m @ xform((x, .19, .46), 0, -.03), bev=.008)
    B.bbox(mat, (.44, .44, .035), m @ xform((0, 0, .465)), bev=.008)
    for z in (.66, .84):
        B.bbox(mat, (.38, .022, .08), m @ xform((0, .2 + (z - .46) * .03, z)), bev=.006)
    for y in (-.19, .19):
        B.bbox(mat, (.38, .02, .03), m @ xform((0, y, .18)))


def door_panel(B, m, rng, w=.95, h=2.1):
    """An old panelled door (leaning or lying), origin at bottom hinge edge."""
    mat = "painted_metal#5f7566"
    for x in (.06, w - .06):
        B.bbox(mat, (.12, .045, h), m @ xform((x, 0, h / 2)), bev=.006, jit=.003, rng=rng)
    for z in (.1, .95, h - .06):
        B.bbox(mat, (w - .22, .045, .14), m @ xform((w / 2, 0, z)), bev=.006)
    for z0, z1 in ((.16, .89), (1.01, h - .12)):
        B.bbox(mat, (w - .22, .018, z1 - z0), m @ xform((w / 2, 0, (z0 + z1) / 2)), bev=.004)
    B.lathe("rust_metal", [(.012, 0), (.012, .04), (.03, .05), (.028, .07), (.001, .075)], m=m @ xform((w - .08, -.02, 1.0), 0, 1.5708), seg=10)

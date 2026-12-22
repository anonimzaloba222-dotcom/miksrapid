"""DERELICT scene: an abandoned, squatted brick industrial building (procedural).

build(tex_dir) -> dict   (see CONTRACT.md)

Plan (Blender X east, Y north):
  main hall   x 0..18,  y 0..12,  h 4.2   (tall steel windows W and S, breach S, roof hole)
  side room   x 0..7,   y 12.4..17.4, h 3.2 (someone lives here; W window)
  corridor    x 18.4..24.4, y 4.4..6.4, h 3.0
  stairs      x 10.2..13.5 along N wall, up to mezzanine x 13.5..18, y 7.8..12 at z 2.2
"""
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector, Matrix, noise  # noqa: E402
import geo  # noqa: E402
import arch  # noqa: E402
import props as P  # noqa: E402
from geo import V, xform, fbm  # noqa: E402

PI = math.pi


class Scene:
    def __init__(self, tex_dir):
        self.B = geo.Builder()
        self.rng = random.Random(1972)
        self.col, self.decals, self.rects, self.problems = [], [], {}, []
        self.sizes = {}
        for d in (tex_dir and os.path.dirname(os.path.abspath(tex_dir)), tex_dir):
            p = d and os.path.join(d, "decals.json")
            if p and os.path.exists(p):
                try:
                    self.sizes = {k: tuple(v["size"]) for k, v in json.load(open(p)).items()}
                    break
                except Exception:  # half-written file: fall back to defaults
                    pass

    def collide(self, lo, hi):
        self.col.append((tuple(float(a) for a in lo), tuple(float(a) for a in hi)))

    def size(self, name):
        if name in self.sizes:
            return self.sizes[name]
        kind = name.split("_")[0]
        return {"tag": (1.1, .6), "throw": (1.9, 1.1), "piece": (3.6, 1.6), "poster": (.55, .8), "stain": (1.2, 1.6),
                "crack": (.9, 1.4), "sheet": (.42, .56), "floor": (1.2, 1.2)}[kind]

    # decal on a wall face; forces the plaster layer under it to be uniform
    def wd(self, wall, s, u, z, name, scale=1.0, plaster=False):
        w, h = self.size(name)
        w, h = w * scale, h * scale
        rect = (u - w / 2, u + w / 2, z - h / 2, z + h / 2)
        key = (id(wall), s)
        hits = [o for o in wall.openings + self.rects.get(key, []) if o[0] < rect[1] and o[1] > rect[0] and o[2] < rect[3] and o[3] > rect[2]]
        if hits or rect[0] < wall.u0 or rect[1] > wall.u1 or rect[2] < 0 or rect[3] > wall.h:
            self.problems.append((name, wall.axis, wall.at, u, z, [tuple(round(v, 2) for v in o[:4]) for o in hits], [round(v, 2) for v in rect]))
        self.rects.setdefault(key, []).append(rect)
        wall.forced[s].append((*rect, plaster and wall.sides[s][1] is not None))
        off = s * (wall.th / 2 + (0.018 if plaster and wall.sides[s][1] else 0.0))
        pos = wall.p(u, z, off)
        nrm = wall.p(0, 0, s) - wall.p(0, 0, 0)
        self.decals.append({"name": name, "pos": tuple(pos), "normal": tuple(nrm), "up": (0.0, 0.0, 1.0), "scale": scale})

    def fd(self, name, x, y, z=0.0, scale=1.0, ang=None):
        a = self.rng.uniform(0, 2 * PI) if ang is None else ang
        self.decals.append({"name": name, "pos": (x, y, z), "normal": (0.0, 0.0, 1.0),
                            "up": (math.cos(a), math.sin(a), 0.0), "scale": scale})


# ---------------------------------------------------------------------- shell
def walls(S):
    B, rng = S.B, S.rng
    Wall = arch.Wall
    inner = ("brick_red", "plaster_peeling", .56, "brick_painted")
    inner2 = ("brick_red", "plaster_dirty", .46, "brick_painted")
    outer = ("brick_red", None, 0, None)
    win_w = [(1.0, 3.2, .9, 3.6), (4.4, 6.6, .9, 3.6), (7.8, 10.0, .9, 3.6)]
    win_s = [(2.0, 4.2, 1.0, 3.6), (5.6, 7.8, 1.0, 3.6), (9.2, 11.4, 1.0, 3.6)]
    breach = (12.15, 15.75, 0.0, 3.3)

    W = Wall('y', -.2, 0, 12, 4.2, .4, {1: inner, -1: outer}, win_w, ext=(-1,))
    So = Wall('x', -.2, -.4, 18.4, 4.2, .4, {1: inner2, -1: outer}, win_s + [breach], ext=(-1,))
    N = Wall('x', 12.2, -.4, 18.4, 4.2, .4, {-1: inner, 1: ("brick_red", "plaster_dirty", .5, "brick_painted")},
             [(3.0, 4.35, 0, 2.3), (8.4, 9.5, 2.55, 3.45), (11.2, 12.3, 2.55, 3.45)])
    E = Wall('y', 18.2, 0, 12, 4.2, .4, {-1: ("brick_red", "plaster_peeling", .62, "brick_painted"), 1: outer},
             [(4.5, 6.2, 0, 2.45)], ext=())
    # side room
    wfront = Wall('y', -.2, 12.0, 17.8, 3.45, .4, {1: ("brick_red", "plaster_dirty", .7, None), -1: outer},
                  [(13.3, 15.7, .85, 2.75)], ext=(-1,))
    se = Wall('y', 7.15, 12.4, 17.4, 3.2, .3, {-1: ("brick_red", "plaster_peeling", .66, None), 1: outer}, ext=(1,))
    sn = Wall('x', 17.6, 0, 7.3, 3.45, .4, {-1: ("brick_red", "plaster_dirty", .64, "brick_painted"), 1: outer}, ext=(1,))
    # corridor
    cs = Wall('x', 4.25, 18.4, 24.4, 3.0, .3, {1: ("brick_red", "plaster_peeling", .55, "tile_dirty"), -1: outer},
              [(19.3, 20.3, .9, 2.55), (21.6, 22.6, .9, 2.55)], ext=(-1,))
    cn = Wall('x', 6.55, 18.4, 24.4, 3.0, .3, {-1: ("brick_red", "plaster_dirty", .6, "tile_dirty"), 1: outer}, ext=(1,))
    ce = Wall('y', 24.55, 4.1, 6.7, 3.0, .3, {-1: ("brick_red", "plaster_peeling", .6, None), 1: outer},
              [(4.9, 6.0, .9, 2.4)], ext=(1,))

    # ---- decals (before building so plaster respects them)
    wd = S.wd
    wd(E, -1, 2.35, 1.75, "piece_01", 1.0, True)
    wd(E, -1, 9.6, 1.05, "throw_01", .9)
    wd(E, -1, 9.0, 3.3, "tag_01", .9, True)
    wd(E, -1, 7.1, 1.6, "tag_02", .8, True)
    wd(E, -1, 11.2, 3.3, "tag_03", .8)
    wd(E, -1, .9, 3.4, "stain_01", 1.0, True)
    wd(E, -1, 7.2, 3.1, "poster_01", 1.0, True)

    wd(N, -1, 6.8, 1.75, "piece_02", .95, True)
    wd(N, -1, 1.2, 1.5, "throw_02", 1.0, True)
    wd(N, -1, 2.25, 2.95, "tag_04", .9)
    wd(N, -1, 9.6, 1.35, "throw_03", .8)
    wd(N, -1, 15.0, 1.1, "tag_05", 1.0)
    wd(N, -1, 16.7, 3.25, "piece_03", .55, True)
    wd(N, -1, 4.9, 3.3, "stain_02", .9, True)
    wd(N, -1, 10.2, 3.2, "crack_01", .8, True)
    wd(N, -1, 14.2, 3.2, "tag_06", .8, True)
    wd(N, -1, 4.62, 1.45, "poster_02", .8, True)

    wd(So, 1, .9, 1.7, "tag_07", 1.0, True)
    wd(So, 1, 16.9, 1.6, "throw_04", .9, True)
    wd(So, 1, 4.9, 2.2, "tag_05", .7)
    wd(So, 1, 8.5, 1.9, "poster_03", 1.0, True)
    wd(So, 1, 17.4, 3.1, "stain_03", .9, True)

    wd(W, 1, 3.8, 1.8, "poster_04", .8, True)
    wd(W, 1, 11.1, 1.7, "tag_02", .8, True)
    wd(W, 1, 7.2, 2.6, "stain_04", .9, True)
    wd(W, 1, .5, 3.0, "crack_02", .7, True)
    wd(W, 1, 11.0, 3.2, "stain_05", .9, True)

    wd(sn, -1, 1.6, 1.85, "poster_05", 1.0, True)
    wd(sn, -1, 2.45, 2.0, "poster_01", .85, True)
    wd(sn, -1, 4.9, 1.7, "tag_06", 1.0, True)
    wd(sn, -1, 6.1, 2.6, "stain_06", .8, True)
    wd(se, -1, 14.0, 1.6, "throw_02", .85, True)
    wd(se, -1, 16.2, 1.5, "tag_03", .9, True)
    wd(se, -1, 15.4, 2.6, "crack_03", .7, True)
    wd(wfront, 1, 16.7, 1.6, "poster_02", .9, True)

    wd(cn, -1, 19.6, 1.6, "tag_07", .9, True)
    wd(cn, -1, 21.5, 1.45, "throw_01", .8, True)
    wd(cn, -1, 23.3, 1.7, "tag_06", .8, True)
    wd(cn, -1, 22.6, 2.52, "stain_01", .65, True)
    wd(cs, 1, 23.5, 1.7, "tag_01", .7, True)
    wd(ce, -1, 4.5, 1.8, "tag_04", .5, True)

    for w in (W, So, N, E, wfront, se, sn, cs, cn, ce):
        w.build(B, rng)

    # ---- south breach: individual bricks around a ragged hole
    def hole(u, z):
        cx = 13.95
        halfw = 1.35 - .12 * z + .3 * fbm(z * 2.1, 3.3, 0) + .12 * fbm(z * 7, 1.0, 0)
        if z > 2.0:
            halfw *= max(0, 1 - ((z - 2.0) / .85) ** 2)
        du = u - cx - .18 * fbm(z * 1.3, 9.0, 0)
        low = z < .16 + .2 * max(0, fbm(u * 3, 4.0, 0)) and abs(du) > halfw - .45
        return abs(du) < halfw and z < 2.85 + .25 * fbm(u * 3.0, 0, 0) and not low
    arch.brick_patch(B, So, *breach, hole, rng)

    # window joinery
    for o in win_w:
        arch.window(B, W, o, rng, inner=1, glass_p=.4, cols=4, rows=5, missing=.2)
        arch.ragged_jamb(B, W, o, rng, 22, side=1)
    for i, o in enumerate(win_s):
        arch.window(B, So, o, rng, inner=1, glass_p=.35, cols=4, rows=5, missing=.25 if i == 2 else .14)
        arch.ragged_jamb(B, So, o, rng, 18, side=1)
    arch.window(B, wfront, (13.3, 15.7, .85, 2.75), rng, inner=1, glass_p=.5, cols=4, rows=3, missing=.15)
    for o in ((19.3, 20.3, .9, 2.55), (21.6, 22.6, .9, 2.55)):
        arch.window(B, cs, o, rng, inner=1, glass_p=.5, cols=2, rows=3, missing=.2, mat="painted_metal#6d6a5c")
    arch.window(B, ce, (4.9, 6.0, .9, 2.4), rng, inner=-1, glass_p=.6, cols=2, rows=3, mat="painted_metal#6d6a5c")
    for o in ((8.4, 9.5, 2.55, 3.45), (11.2, 12.3, 2.55, 3.45)):
        arch.window(B, N, o, rng, inner=-1, glass_p=.7, cols=3, rows=2, sill=False)
    for wall, o, sd in ((N, (3.0, 4.35, 0, 2.3), -1), (E, (4.5, 6.2, 0, 2.45), -1)):
        arch.ragged_jamb(B, wall, o, rng, 14, side=sd)
        # timber lintel
        c = wall.p((o[0] + o[1]) / 2, o[3] + .07, 0)
        size = (o[1] - o[0] + .35, wall.th + .05, .14) if wall.axis == 'x' else (wall.th + .05, o[1] - o[0] + .35, .14)
        B.bbox("wood_planks#5a452f", size, xform(c), bev=.015, jit=.012, rng=rng)

    # ---- colliders
    H = 4.2
    S.collide((-.4, -.4, 0), (0, 17.8, H))                  # west (incl. side room)
    S.collide((-.4, -.4, 0), (18.4, 0, H))                  # south
    S.collide((-.4, 12, 0), (3.0, 12.4, H))                 # north, split at door
    S.collide((4.35, 12, 0), (18.4, 12.4, H))
    S.collide((18, 0, 0), (18.4, 4.5, H))                   # east, split at door
    S.collide((18, 6.2, 0), (18.4, 12.4, H))
    S.collide((7.0, 12.4, 0), (7.3, 17.4, H))
    S.collide((0, 17.4, 0), (7.3, 17.8, H))
    S.collide((18.4, 4.1, 0), (24.4, 4.4, 3))
    S.collide((18.4, 6.4, 0), (24.4, 6.7, 3))
    S.collide((24.4, 4.1, 0), (24.7, 6.7, 3))


def floors_ceilings(S):
    B, rng = S.B, S.rng

    def none(x, y):
        return False
    # ground floors (slightly different finishes per room)
    arch.slab_with_holes(B, "concrete_floor", -.02, 18.02, -.02, 12.02, 0.0, none, 2.0, False, rng)
    arch.slab_with_holes(B, "wood_floor", 0, 7.02, 12.38, 17.42, 0.0, none, 1.75, False, rng)
    arch.slab_with_holes(B, "tile_dirty", 18.38, 24.42, 4.38, 6.42, 0.0, none, 1.0, False, rng)
    B.quad("concrete_floor", (3.0, 12.0, .001), (4.35, 12.0, .001), (4.35, 12.4, .001), (3.0, 12.4, .001))
    B.quad("concrete_floor", (18.0, 4.5, .001), (18.4, 4.5, .001), (18.4, 6.2, .001), (18.0, 6.2, .001))
    S.collide((-.5, -.5, -.3), (25, 18, 0))

    def roof_hole(x, y):
        dx, dy = (x - 7.3) / 2.1, (y - 4.5) / 1.75
        d = math.hypot(dx, dy) + .28 * fbm(x * 1.3, y * 1.3, 4.0) + .1 * fbm(x * 4, y * 4, 1.0)
        d2 = math.hypot(x - 2.6, y - 2.4) / .65 + .4 * fbm(x * 2, y * 2, 9)
        d3 = math.hypot(x - 10.4, y - 1.9) / 1.05 + .35 * fbm(x * 2, y * 2, 5)
        return d < 1.0 or d2 < 1.0 or d3 < 1.0
    arch.slab_with_holes(B, "concrete_ceiling", -.02, 18.02, -.02, 12.02, 4.2, roof_hole, .22, True, rng, thick=.3)
    arch.slab_with_holes(B, "concrete_wall", -.4, 18.4, -.4, 12.4, 4.5, roof_hole, .45, False, rng, flags={"exterior": True})
    arch.slab_with_holes(B, "concrete_ceiling", 0, 7.02, 12.38, 17.42, 3.2, none, 1.75, True, rng)
    B.box("concrete_wall", (-.4, 12.4, 3.45), (7.4, 17.8, 3.55), exterior=True)

    def corr_hole(x, y):
        return math.hypot(x - 22.9, y - 5.6) / .7 + .4 * fbm(x * 2.5, y * 2.5, 2) < 1
    arch.slab_with_holes(B, "concrete_ceiling", 18.38, 24.42, 4.38, 6.42, 3.0, corr_hole, .2, True, rng, thick=.2)
    arch.slab_with_holes(B, "concrete_wall", 18.4, 24.7, 4.1, 6.7, 3.2, corr_hole, .3, False, rng, flags={"exterior": True})
    # parapet
    for lo, hi in (((-.4, -.4, 4.2), (-.1, 12.4, 4.85)), ((-.4, -.4, 4.2), (18.4, -.1, 4.75)),
                   ((-.4, 12.1, 4.2), (18.4, 12.4, 4.9)), ((18.1, -.4, 4.2), (18.4, 12.4, 4.8))):
        B.box("brick_red", lo, hi, exterior=True)


def ibeam(B, a, b, h=.26, w=.14, mat="rust_metal"):
    a, b = V(a), V(b)
    d = b - a
    m = Matrix.Translation((a + b) / 2) @ d.to_track_quat('X', 'Z').to_matrix().to_4x4()
    L = d.length
    for z, sz in ((h / 2 - .012, (L, w, .024)), (-h / 2 + .012, (L, w, .024)), (0, (L, .016, h - .03))):
        B.bbox(mat, sz, m @ xform((0, 0, z)), bev=.004)


def structure(S):
    B, rng = S.B, S.rng
    for x in (4.8, 11.4):
        for y in (4.0, 8.0):
            ibeam_v = [(.2, .02, 0, .09), (.2, .02, 0, -.09), (.018, .17, 0, 0)]
            for sx, sy, ox, oy in ibeam_v:
                B.bbox("rust_metal", (sx, sy, 3.6), xform((x + ox, y + oy, 2.1)), bev=.004)
            B.bbox("concrete_wall", (.42, .42, .32), xform((x, y, .15), rng.uniform(-.04, .04)), bev=.03, jit=.015, rng=rng)
            B.bbox("rust_metal", (.34, .34, .025), xform((x, y, .325)), bev=.004)
            for dx in (-.13, .13):
                for dy in (-.13, .13):
                    B.lathe("rust_metal", [(.018, .33), (.018, .37)], m=xform((x + dx, y + dy, 0)), seg=6, smooth=False)
            B.bbox("rust_metal", (.3, .3, .03), xform((x, y, 3.9)), bev=.004)
            S.collide((x - .21, y - .21, 0), (x + .21, y + .21, 4.2))
    for y in (4.0, 8.0):
        ibeam(B, (0, y, 4.04), (18, y, 4.04))
    for x in (4.8, 11.4, 15.6):
        ibeam(B, (x, 0, 4.11), (x, 12, 4.11), h=.17, w=.1)
    # pilasters
    for x in (4.9, 8.5, 16.5):
        if x != 8.5:
            B.bbox("brick_painted", (.45, .12, 4.2), xform((x, .05, 2.1)), bev=.012)
    for y in (3.8, 7.2):
        B.bbox("brick_painted", (.12, .42, 4.2), xform((.05, y, 2.1)), bev=.012)

    # ---- collapsed ceiling: joists, lath, hanging slab, cables
    for i in range(7):
        y = 2.95 + i * .52
        k = rng.random()
        if k < .35:      # intact joist spanning the hole
            P.plank(B, (4.9, y, 4.17), (9.7, y, 4.16), .07, .16, rng, "wood_planks#5b4632", splinter=False)
        elif k < .7:     # broken, hanging from one side
            a = (4.9, y, 4.14)
            b = (6.2 + rng.uniform(0, .8), y + rng.uniform(-.2, .2), 3.0 + rng.uniform(-.5, .5))
            P.plank(B, a, b, .07, .15, rng, "wood_planks#5b4632")
            P.plank(B, (9.7, y, 4.15), (8.9 + rng.uniform(-.3, .3), y, 4.0), .07, .15, rng, "wood_planks#5b4632")
        else:
            P.plank(B, (9.7, y, 4.14), (8.0, y + rng.uniform(-.2, .2), 3.55), .07, .15, rng, "wood_planks#5b4632")
    # one joist fallen to the floor
    P.plank(B, (5.6, 5.5, .15), (8.9, 3.9, 2.35), .09, .18, rng, "wood_planks#4a3826")
    P.plank(B, (6.0, 3.1, .12), (8.8, 5.6, .55), .08, .17, rng, "wood_planks#4a3826")
    # laths sagging from the ragged edge
    for _ in range(90):
        a = rng.uniform(0, 2 * PI)
        x, y = 7.3 + math.cos(a) * 2.15, 4.5 + math.sin(a) * 1.8
        inx, iny = -math.cos(a), -math.sin(a)
        L = rng.uniform(.25, 1.0)
        dz = rng.uniform(.05, .9) * L
        P.plank(B, (x - inx * .25, y - iny * .25, 4.18 - rng.uniform(0, .03)),
                (x + inx * L * .7 + rng.uniform(-.2, .2), y + iny * L * .7 + rng.uniform(-.2, .2), 4.15 - dz),
                rng.uniform(.028, .045), .008, rng, "wood_planks#8a7152", splinter=False)
    for _ in range(26):   # hanging plaster/concrete lumps and rebar
        a = rng.uniform(0, 2 * PI)
        x, y = 7.3 + math.cos(a) * 2.0, 4.5 + math.sin(a) * 1.65
        p = V((x, y, 4.22))
        q = p + V((-math.cos(a) * rng.uniform(.1, .6), -math.sin(a) * rng.uniform(.1, .6), -rng.uniform(.05, .5)))
        B.tube("rust_metal", [p + V((math.cos(a) * .3, math.sin(a) * .3, 0)), p, p.lerp(q, .6) + V((0, 0, .03)), q], .006, seg=4)
        if rng.random() < .5:
            B.chunk(rng.choice(("concrete_ceiling", "plaster_dirty")), (rng.uniform(.08, .2), rng.uniform(.08, .2), .06), tuple(q), rng)
    # a big slab piece leaning on the mound
    B.bbox("concrete_ceiling", (1.5, 1.0, .14), xform((8.3, 4.9, .55), .5, .05, -.42), bev=.02, jit=.12, rng=rng)
    B.bbox("concrete_ceiling", (.7, .6, .13), xform((6.2, 4.0, .42), 2.1, .3, .15), bev=.02, jit=.1, rng=rng)
    for a, b, sag in (((5.2, 3.2, 4.15), (9.0, 5.5, 4.1), 1.1), ((6.0, 6.1, 4.15), (7.6, 4.0, 2.0), .15),
                      ((8.8, 3.0, 4.15), (8.2, 3.6, 1.5), .1), ((0.05, 3.9, 3.7), (4.8, 4.0, 3.8), .5),
                      ((11.4, 4.0, 3.85), (15.6, 8.0, 3.9), .6), ((11.4, 8.0, 3.8), (11.5, 11.9, 2.6), .35)):
        P.cable(B, a, b, sag, rng, r=.009)


def stairs_mezz(S):
    B, rng = S.B, S.rng
    n, rise, run, x0, ya, yb = 11, .2, .3, 10.2, 10.75, 11.97
    for i in range(n):
        x, top = x0 + i * run, (i + 1) * rise
        if i < n - 1:
            B.bbox("wood_planks#6a4f35", (run + .03, yb - ya, .045), xform((x + run / 2, (ya + yb) / 2, top - .022), rng.uniform(-.008, .008)), bev=.008, jit=.004, rng=rng)
        B.bbox("rust_metal", (.02, yb - ya, rise - .05), xform((x + .01, (ya + yb) / 2, top - rise / 2 - .02)), bev=.002) if i % 4 == 0 else None
        S.collide((x, ya, 0), (x + run, 12, top))
    for y in (ya - .025, yb + .012):
        P.plank(B, (x0 - .1, y, .02), (x0 + (n - 1) * run + .2, y, 2.14), .035, .24, rng, "rust_metal", splinter=False)
    # stair handrail
    for i in (0, 3, 6, 9):
        x = x0 + i * run + .15
        B.tube("rust_metal", [(x, ya - .02, (i + 1) * rise - .1), (x, ya - .02, (i + 1) * rise + .95)], .018, seg=6)
    B.tube("rust_metal", [(x0 + .1, ya - .02, 1.1), (x0 + 3.25, ya - .02, 3.12)], .025)
    S.collide((10.5, ya - .06, 0), (13.5, ya, 3.1))
    # mezzanine deck: boards on steel joists
    y = 7.82
    while y < 12.0:
        w = min(.19, 12.0 - y)
        x = 13.5
        while x < 18:
            L = min(rng.uniform(1.4, 2.8), 18 - x)
            B.bbox("wood_planks", (L - .006, w - .008, .035), xform((x + L / 2, y + w / 2, 2.182 - rng.uniform(0, .006))), bev=.005, jit=.003, rng=rng)
            x += L
        y += w
    for x in (13.56, 14.7, 15.8, 16.9, 17.9):
        ibeam(B, (x, 7.82, 2.08), (x, 12, 2.08), h=.16, w=.09)
    ibeam(B, (13.5, 7.87, 1.91), (18, 7.87, 1.91), h=.2, w=.1)
    for x in (13.6, 15.9):
        B.tube("rust_metal", [(x, 7.9, 0), (x, 7.9, 1.85)], .055, seg=10)
        B.bbox("rust_metal", (.2, .2, .02), xform((x, 7.9, .01)))
        S.collide((x - .07, 7.83, 0), (x + .07, 7.97, 2.2))
    S.collide((13.5, 7.8, 2.0), (18, 12, 2.2))
    # railing
    for a, b in (((13.55, 7.85), (17.98, 7.85)), ((13.55, 7.85), (13.55, 10.7))):
        a, b = V((*a, 2.2)), V((*b, 2.2))
        L = (b - a).length
        k = int(L / 1.1)
        for i in range(k + 1):
            p = a.lerp(b, i / k)
            B.tube("rust_metal", [p, p + V((0, 0, 1.0))], .02, seg=6)
        B.tube("painted_metal#8b7a2a", [a + V((0, 0, 1)), a.lerp(b, .5) + V((0, 0, .97)), b + V((0, 0, 1))], .025)
        B.tube("rust_metal", [a + V((0, 0, .5)), b + V((0, 0, .5))], .012, seg=6)
    S.collide((13.5, 7.8, 2.2), (18, 7.9, 3.25))
    S.collide((13.5, 7.8, 2.2), (13.6, 10.7, 3.25))
    # mezzanine life: a lookout nest
    P.soft_box(B, "fabric_mattress", (.85, 1.85, .14), xform((17.3, 10.6, 2.27), .05), rng, round=.06, wr=.012, sag=.03)
    P.cloth(B, "fabric_nylon#3d4f6b", 17.25, 10.2, 1.1, 1.3, .3, lambda x, y: 2.34 if 16.9 < x < 17.72 and 9.7 < y < 11.5 else 2.2, rng, nx=28, ny=28)
    S.collide((16.85, 9.65, 2.2), (17.75, 11.55, 2.36))
    P.milk_crate(B, xform((15.9, 11.6, 2.2), .2))
    P.cardboard_box(B, xform((14.6, 11.55, 2.2), -.1), (.6, .45, .4), rng)
    S.collide((14.3, 11.3, 2.2), (14.9, 11.8, 2.6))
    P.bottles_cans(B, (15.0, 17.5, 8.1, 11.8), 30, rng, z=2.2)
    P.litter(B, (14.0, 17.8, 8.1, 11.8), 50, rng, z=2.2)
    P.butts(B, 16.0, 8.4, .4, 40, rng, z=2.2)
    P.dirt_patches(B, (13.6, 18, 7.9, 12), 8, rng, z=2.2, rmax=.5)


# ---------------------------------------------------------------------- hall
def hall(S):
    B, rng = S.B, S.rng
    # rubble
    h = P.mound(B, 7.4, 4.7, 1.9, 1.5, .6, rng, n=280)
    P.mound(B, 13.6, .55, 1.0, .8, .42, rng, n=110)
    P.mound(B, 14.9, -1.0, 1.4, .9, .4, rng, z=-.08, n=90)
    P.mound(B, 16.9, 10.9, 1.1, 1.0, .5, rng, n=110)
    P.mound(B, .5, 11.2, .8, .9, .35, rng, n=60)
    P.mound(B, 2.3, .45, .9, .5, .22, rng, n=50)
    S.collide((6.3, 3.9, 0), (8.6, 5.6, .3))
    S.collide((7.7, 4.4, 0), (8.8, 5.4, .58))
    S.collide((12.2, -.55, 0), (15.7, -.3, 3.3))        # breach is not passable
    S.collide((16.3, 10.3, 0), (17.6, 11.6, .5))

    # ---- fire circle
    P.barrel(B, xform((4.1, 6.7, 0)), rng)
    S.collide((3.8, 6.4, 0), (4.4, 7.0, .92))
    P.chair(B, xform((3.1, 7.4, 0), .9), rng)
    S.collide((2.88, 7.18, 0), (3.32, 7.62, .9))
    P.milk_crate(B, xform((5.2, 7.3, 0), .5), mat="plastic#a33a22")
    S.collide((5.02, 7.12, 0), (5.38, 7.48, .3))
    P.chair(B, xform((3.0, 5.6, .22), 2.4, 1.55), rng)      # knocked over
    for _ in range(40):
        a, d = rng.uniform(0, 2 * PI), rng.uniform(.3, .8)
        B.chunk("charred", (rng.uniform(.03, .16), .04, .03), (4.1 + math.cos(a) * d, 6.7 + math.sin(a) * d, .02), rng, **P.SMALL)
    P.butts(B, 4.6, 7.1, .7, 110, rng)
    P.bottles_cans(B, (2.6, 5.8, 5.6, 8.0), 24, rng)

    # ---- sofa facing the west windows
    m = xform((2.45, 9.0, 0), -PI / 2 + .12)
    P.sofa(B, m, rng)
    S.collide((1.95, 8.0, 0), (2.95, 10.0, .75))
    P.cloth(B, "fabric_nylon#5a6148", 2.4, 8.55, .9, .9, .5,
            lambda x, y: .5 if 2.0 < x < 2.8 and 8.1 < y < 9.0 else .02, rng, nx=28, ny=28, fold=.05)
    B.bbox("wood_planks", (.6, .95, .05), xform((1.15, 9.0, .4), .15), bev=.008)     # low table
    for dx, dy in ((-.22, -.38), (.22, -.38), (-.22, .38), (.22, .38)):
        B.bbox("brick_red", (.2, .1, .37), xform((1.15 + dx, 9.0 + dy, .19), .2), bev=.008)
    for i in range(3):
        P.candle(B, (1.0 + rng.random() * .3, 8.7 + i * .22, .425), rng)
    P.bottles_cans(B, (.95, 1.35, 8.7, 9.35), 6, rng, z=.425, lying=.2)
    S.collide((.8, 8.45, 0), (1.5, 9.55, .45))

    # radiators under windows
    for y in (2.1, 8.9):
        P.radiator(B, xform((.14, y, 0), PI / 2))
        S.collide((0, y - .6, 0), (.25, y + .6, .75))
    P.radiator(B, xform((6.7, .14, 0), 0))
    S.collide((6.1, 0, 0), (7.3, .25, .75))
    P.radiator(B, xform((1.0, 4.9, .09), 1.9, 1.5708), n=9)   # ripped out, lying

    # trolley & pallets
    P.trolley(B, xform((10.0, 2.5, 0), 2.6))
    S.collide((9.55, 2.1, 0), (10.45, 2.9, 1.05))
    for k in range(4):
        P.cardboard_box(B, xform((10.0 + rng.uniform(-.15, .15), 2.5 + rng.uniform(-.1, .1), .5 + k * .04), rng.uniform(0, 3)),
                        (.24, .2, .16), rng, open_=k == 3)
    for i, z in enumerate((0, .144, .288)):
        P.pallet(B, xform((16.7 + rng.uniform(-.05, .05), 1.1, z), rng.uniform(-.1, .1)), rng, broken=.05 + i * .15)
    S.collide((16.05, .65, 0), (17.35, 1.55, .43))
    P.pallet(B, xform((17.65, 2.6, .55), PI / 2) @ xform((0, 0, 0), 0, 1.3), rng)
    S.collide((17.4, 2.0, 0), (18, 3.2, 1.1))
    P.pallet(B, xform((10.6, 6.3, 0), .7), rng, broken=.4)
    for i in range(3):
        x, y = 15.3 + i * .5, .6 + rng.uniform(-.1, .1)
        P.barrel(B, xform((x + i * .1, y, 0), rng.random() * 3), rng, mat=("painted_metal#39546a", "rust_metal", "painted_metal#7a3326")[i], burnt=False) if i < 1 else None
    P.barrel(B, xform((11.9, .55, 0)), rng, mat="painted_metal#39546a", burnt=False)
    S.collide((11.6, .25, 0), (12.2, .85, .92))

    # leaning door, sheets of corrugated iron, lumber
    P.door_panel(B, xform((17.75, 6.45, 0), PI / 2) @ xform((0, 0, 0), 0, -.12), rng)
    S.collide((17.55, 6.4, 0), (18, 7.45, 2.0))
    for k in range(3):
        corrugated(B, xform((5.6 + k * .14, 11.72 - k * .09, 0), rng.uniform(-.06, .06), -.14), 1.05, 2.1 - k * .12, rng)
    S.collide((5.55, 11.45, 0), (7.1, 12, 1.9))
    for k in range(7):
        x = 17.2 + rng.uniform(-.2, .25)
        P.plank(B, (x - .45, 7.3 + k * .07, .03), (x + .5, 7.25 + k * .05 + rng.uniform(-.1, .1), 2.0 + rng.uniform(-.4, .3)), .09, .025, rng) if False else None
    for k in range(6):
        y = 4.0 - k * .11
        P.plank(B, (17.45 - rng.random() * .2, y, .03), (17.95, y + rng.uniform(-.08, .08), 1.7 + rng.uniform(-.5, .5)), .1, .025, rng)

    # shelving on the north wall by the door
    for z in (.45, 1.05, 1.65):
        B.bbox("wood_planks", (1.3, .32, .03), xform((1.5, 11.82, z), 0, 0, rng.uniform(-.02, .05) if z > 1.5 else 0), bev=.005)
        P.bottles_cans(B, (.95, 2.1, 11.74, 11.9), 7 if z < 1.5 else 3, rng, z=z + .016, lying=.2)
    for x in (.87, 2.13):
        B.bbox("rust_metal", (.035, .035, 1.8), xform((x, 11.68, .9)))
    S.collide((.8, 11.6, 0), (2.2, 12, 1.7))

    # services
    P.pipe(B, [(.12, 11.86, 3.5), (8.0, 11.86, 3.5), (8.0, 11.86, 3.75), (17.9, 11.86, 3.75)], .055, brackets=1.6)
    P.pipe(B, [(.15, 11.8, 0), (.15, 11.8, 3.28), (7.6, 11.8, 3.28)], .03, mat="painted_metal#7a2d22", brackets=1.4)
    P.pipe(B, [(17.88, 11.7, 0), (17.88, 11.7, 3.6), (17.88, 6.5, 3.6), (17.88, 6.5, 2.75), (17.88, .3, 2.75), (17.88, .3, 4.2)], .045, brackets=1.7)
    P.pipe(B, [(.25, .1, 3.85), (12.0, .1, 3.85)], .04, mat="painted_metal#8d8a7c", brackets=2.0)
    for p in (((.03, 11.0, 4.2), (.03, 11.0, 1.4)), ((12.4, 11.97, 2.5), (12.4, 11.97, 0)), ((17.97, 3.9, 4.2), (17.97, 3.9, 1.3))):
        P.pipe(B, list(p), .014, mat="painted_metal#9a978c", brackets=.8, seg=6)
    for x, y in ((.05, 11.0), (17.94, 3.9), (12.4, 11.93)):
        B.bbox("painted_metal#6b7568", (.1 if x < 1 or x > 17 else .34, .34 if x < 1 or x > 17 else .1, .46), xform((x, y, 1.4)), bev=.012)
    # broken conduit lamp fittings
    for x, y in ((3.0, 6.0), (9.0, 8.8), (13.6, 3.0)):
        B.tube("plastic#181818", [(x, y, 4.2), (x + .03, y, 3.5)], .005, seg=4)
        B.lathe("painted_metal#33483c", [(.2, 0), (.17, .07), (.05, .15), (.03, .2)], m=xform((x + .03, y, 3.3), 0, .2), seg=14, caps=False)

    # ---- filth
    full = (.1, 17.9, .1, 11.9)
    P.dirt_patches(B, full, 70, rng, rmin=.12, rmax=.55)
    P.scatter_debris(B, full, 1050, rng, edge_bias=True)
    P.scatter_debris(B, full, 480, rng, smax=.07)
    P.scatter_debris(B, (5.0, 10.0, 2.4, 6.8), 420, rng, smax=.17)
    P.scatter_debris(B, (12.3, 15.8, .05, 2.2), 260, rng, smax=.15)
    P.bricks_loose(B, (.3, 17.6, .3, 11.6), 90, rng)
    P.bricks_loose(B, (12.0, 16.0, .2, 2.6), 45, rng)
    P.planks_scatter(B, (4.4, 10.5, 2.2, 7.2), 36, rng)
    P.planks_scatter(B, (.5, 17.5, .4, 11.4), 34, rng)
    P.litter(B, full, 230, rng)
    P.litter(B, (.1, 3.0, .1, 11.9), 90, rng)
    P.floor_glass(B, (.1, 1.4, .6, 10.4), 220, rng)
    P.floor_glass(B, (1.6, 11.6, .1, 1.2), 200, rng)
    P.bottles_cans(B, full, 60, rng, lying=.85)
    P.bottles_cans(B, (16.0, 17.8, 8.2, 10.0), 14, rng)
    P.butts(B, 14.6, 5.0, 1.2, 60, rng)
    clumps = [(.6, 2.0, .7), (.7, 5.4, .8), (13.9, .7, 1.0), (6.5, .6, 1.0), (7.3, 4.6, 1.2)]
    P.dead_leaves(B, full, 1300, rng, clumps=clumps)
    P.clothes_pile(B, 8.9, 10.2, 0, rng, n=3)
    P.shoe(B, xform((6.0, 8.3, 0), .7), rng)
    P.shoe(B, xform((12.3, 4.9, .05), 2.9, 1.4), rng, tint="#7a2f28")
    for x, y, t in ((8.2, 9.8, True), (1.0, 1.0, False), (12.6, 11.2, False), (5.7, 1.3, True)):
        P.bucket(B, (x, y, 0), rng, mat=rng.choice(("plastic#8c8f8a", "plastic#d8d4c6", "plastic#a8461f")), tipped=t)
    # tyre-like coil and a fallen ventilation duct
    for r, z in ((.3, .08), (.3, .2)):
        pts = [(12.6 + math.cos(a / 20 * 2 * PI) * r, 10.0 + math.sin(a / 20 * 2 * PI) * r, z) for a in range(21)]
        B.tube("plastic#141414", pts, .075, seg=8, caps=False)
    S.collide((12.25, 9.65, 0), (12.95, 10.35, .28))
    B.tube("rust_metal", [(9.2, 7.0, .18), (10.1, 7.35, .19), (10.9, 7.2, .2)], .17, seg=12, smooth=False, caps=False)
    S.collide((9.2, 6.9, 0), (10.9, 7.45, .34))

    # plants creeping in
    P.weeds(B, .25, 5.3, .5, 40, rng, h=.45)
    P.weeds(B, 13.0, .2, .5, 35, rng, h=.55)
    P.weeds(B, 14.9, .15, .45, 30, rng, h=.4)
    P.weeds(B, 8.6, 5.9, .35, 14, rng, h=.3)
    P.ivy(B, (0.0, 10.3, 3.9), (1, 0, 0), (0, 1, 0), rng, length=2.6, vines=8, leaves=75)
    P.ivy(B, (0.0, 4.2, 3.75), (1, 0, 0), (0, 1, 0), rng, length=1.4, vines=4, leaves=45)
    P.ivy(B, (15.7, 0.0, 3.4), (0, 1, 0), (1, 0, 0), rng, length=3.0, vines=8, leaves=75)
    P.ivy(B, (12.0, 0.0, 3.5), (0, 1, 0), (1, 0, 0), rng, length=1.5, vines=3, leaves=50)
    P.ivy(B, (5.2, 3.2, 4.15), (0, 0, -1), (1, 0, 0), rng, length=1.3, vines=5, leaves=40)

    for n, x, y, sc in (("floor_01", 3.6, 6.2, 1.3), ("floor_02", 11.0, 4.5, 1.6), ("floor_01", 14.5, 7.0, 1.0),
                        ("sheet_01", 6.1, 7.6, 1), ("sheet_02", 12.2, 3.4, 1), ("sheet_03", 3.6, 3.6, 1),
                        ("sheet_04", 13.9, 5.9, 1), ("sheet_01", 15.6, 3.6, 1), ("floor_02", 2.0, 2.6, 1.0)):
        S.fd(n, x, y, scale=sc)


def corrugated(B, m, w, h, rng, back=True):
    seed = rng.uniform(0, 9)

    def fn(u, v):
        return (u * w, .018 * math.sin(u * w * 2 * PI / .09) + .03 * fbm(u * 2 + seed, v * 2, 0), v * h * (1 + .02 * fbm(u * 9, seed, 0)))
    B.grid("rust_metal", int(w / .03), 3, fn, m=m)
    if back:
        B.grid("rust_metal", int(w / .03), 3, lambda u, v: V(fn(u, v)) + V((0, .004, 0)), m=m, flip=True)


# ---------------------------------------------------------------- side room
def side_room(S):
    B, rng = S.B, S.rng
    # mattress under the back wall, in the window light
    mm = xform((4.0, 16.75, .12), .03)
    P.soft_box(B, "fabric_mattress", (1.95, 1.1, .2), mm, rng, round=.07, wr=.008, sag=.035, n=16)
    S.collide((3.0, 16.2, 0), (5.0, 17.4, .22))

    def bed(x, y):
        dx = max(0, abs(x - 4.0) - .95)
        dy = max(0, abs(y - 16.75) - .52)
        d = math.hypot(dx, dy)
        return .2 * max(0, 1 - (d / .16) ** 2) if d < .16 else .002
    P.cloth(B, "fabric_nylon#3c5560", 4.45, 16.55, 1.3, 1.5, .25, bed, rng, nx=52, ny=60, fold=.055)
    P.soft_box(B, "fabric_mattress#c9bfae", (.42, .62, .13), xform((3.3, 16.8, .29), .2, .1), rng, round=.065, wr=.02, sag=.03)
    P.sleeping_bag(B, xform((3.6, 15.5, 0), -.12), rng)

    # crate table with candle stubs
    for dx in (-.19, .19):
        P.milk_crate(B, xform((5.75 + dx, 15.7, 0), dx * .1), mat="plastic#b0832a")
    pallet_top = .3
    B.bbox("wood_planks#7a5a38", (.9, .55, .035), xform((5.75, 15.7, pallet_top), .04), bev=.008)
    for dx, dy, hh in ((-.3, .1, .14), (-.22, .02, .05), (.28, -.12, .09), (-.34, -.08, .025)):
        P.candle(B, (5.75 + dx, 15.7 + dy, pallet_top + .018), rng, h=hh)
    P.bottle(B, (5.95, 15.85, pallet_top + .018), rng)
    for p in ((5.7, 15.55), (6.02, 15.6), (5.55, 15.87)):
        P.can(B, (*p, pallet_top + .018), rng)
    paper_z = pallet_top + .02
    P.paper(B, 5.85, 15.7, paper_z, rng)
    P.butts(B, 5.6, 15.65, .1, 14, rng, z=paper_z)
    S.collide((5.3, 15.4, 0), (6.2, 16.0, .33))

    P.camp_stove(B, xform((6.45, 14.7, 0), .8))
    S.collide((6.25, 14.5, 0), (6.65, 14.9, .35))
    B.lathe("painted_metal#8b3a2a", [(.07, 0), (.07, .2), (.03, .25), (.025, .28)], m=xform((6.68, 14.35, 0)), seg=14)
    P.can(B, (6.3, 15.05, 0), rng)
    P.can(B, (6.55, 15.1, 0), rng, lying=True)

    # sofa-chair corner & torn sofa against the east side
    P.chair(B, xform((5.9, 13.3, 0), -2.3), rng)
    S.collide((5.68, 13.08, 0), (6.12, 13.52, .9))
    P.cloth(B, "fabric_nylon#6b2f2a", 5.9, 13.3, .75, .9, .8,
            lambda x, y: .49 if abs(x - 5.9) < .2 and abs(y - 13.3) < .2 else .12, rng, nx=20, ny=24, fold=.03, thick=.006)

    # shelves of crates on the west-south corner
    for i, (z, x) in enumerate(((0, 1.0), (.28, 1.02), (.56, .98), (0, 1.38), (.28, 1.36))):
        P.milk_crate(B, xform((x, 12.65, z), rng.uniform(-.08, .08)), mat=("plastic#2f5c9a", "plastic#a33a22", "plastic#2e6b46")[i % 3])
    S.collide((.8, 12.4, 0), (1.55, 12.85, .84))
    P.bottles_cans(B, (.9, 1.1, 12.6, 12.72), 3, rng, z=.85, lying=.2)
    P.cardboard_box(B, xform((1.38, 12.66, .57), .2), (.3, .26, .2), rng)

    P.barrel(B, xform((6.5, 16.85, 0)), rng)
    S.collide((6.2, 16.55, 0), (6.8, 17.15, .92))
    P.backpack(B, xform((5.3, 17.15, 0), .2) @ xform((0, 0, 0), 0, -.12), rng)
    P.bucket(B, (.45, 16.9, 0), rng, mat="plastic#d8d4c6")
    P.bucket(B, (.5, 16.45, 0), rng)
    P.cardboard_box(B, xform((.7, 17.0, 0), .5), (.5, .4, .35), rng)
    # flattened cardboard as rugs
    for x, y, a in ((2.3, 16.6, .2), (4.9, 14.6, 1.1), (2.0, 13.7, -.4)):
        B.bbox("cardboard", (1.1, .8, .008), xform((x, y, .006), a), bev=.002, jit=.02, rng=rng)

    P.clothes_pile(B, 1.5, 16.4, 0, rng, n=5)
    P.clothes_pile(B, 6.4, 12.9, 0, rng, n=4, r=.35)
    for x, y, a, t in ((2.8, 15.0, 1.9, "#3a3128"), (2.62, 14.82, 2.3, "#3a3128"), (5.1, 12.8, .4, "#8c8a85")):
        P.shoe(B, xform((x, y, 0), a), rng, tint=t)
    S.collide((.3, 16.2, 0), (1.0, 17.4, .34))

    # washing line with hanging cloth
    a, b = V((.0, 16.0, 2.35)), V((7.0, 15.2, 2.3))
    P.cable(B, a, b, .14, rng, r=.004, mat="plastic#c9c2a8")
    for t, w, hh, tint in ((.52, .45, .7, "#70757c"), (.62, .3, .45, "#8b6f4a"), (.78, .55, .9, "#40485a")):
        p = a.lerp(b, t)
        z = p.z - .14 * 4 * t * (1 - t)
        d = (b - a).normalized() * w
        P.curtain(B, "fabric_nylon" + tint, (p.x, p.y, z), (p.x + d.x, p.y + d.y, z), z - hh, (0, 1, 0), rng)
    # makeshift curtain half drawn across the window, and blanket at the doorway
    P.curtain(B, "fabric_sofa#7a3b30", (.1, 14.95, 2.85), (.1, 16.0, 2.82), .35, (1, 0, 0), rng)
    P.curtain(B, "fabric_nylon#55503f", (2.95, 12.52, 2.33), (3.45, 12.5, 2.33), .08, (0, 1, 0), rng)

    full = (.1, 6.9, 12.5, 17.3)
    P.litter(B, full, 70, rng)
    P.bottles_cans(B, full, 30, rng)
    P.butts(B, 4.9, 15.4, .7, 80, rng)
    P.scatter_debris(B, full, 320, rng, edge_bias=True, smax=.06)
    P.scatter_debris(B, full, 90, rng, smax=.035)
    P.dirt_patches(B, full, 12, rng, rmax=.6)
    P.floor_glass(B, (.1, .9, 13.3, 15.7), 60, rng)
    P.dead_leaves(B, full, 200, rng, clumps=[(.5, 14.4, .5)])
    P.ivy(B, (0.0, 13.35, 2.9), (1, 0, 0), (0, 1, 0), rng, length=1.6, vines=4, leaves=45)
    for n, x, y, sc in (("sheet_02", 2.6, 14.2, 1), ("sheet_04", 4.6, 13.4, 1), ("floor_01", 5.6, 14.6, .9)):
        S.fd(n, x, y, scale=sc)
    # bare hanging bulb
    B.tube("plastic#181818", [(3.6, 14.8, 3.2), (3.62, 14.8, 2.45)], .004, seg=4)
    B.lathe("plastic#d9d4bd", [(.001, 0), (.035, .025), (.033, .06), (.015, .09), (.016, .12)], m=xform((3.62, 14.8, 2.33)), seg=10)


def corridor(S):
    B, rng = S.B, S.rng
    P.pipe(B, [(18.45, 6.28, 2.55), (24.3, 6.28, 2.55)], .05, brackets=1.5)
    P.pipe(B, [(18.45, 4.55, 2.75), (23.0, 4.55, 2.75), (23.0, 4.55, 0)], .028, mat="painted_metal#7a2d22", brackets=1.0)
    for x in (19.0, 20.8, 22.2, 23.6):
        B.bbox("wood_planks#4a3826", (.1, 2.05, .14), xform((x, 5.4, 2.92), rng.uniform(-.03, .03)), bev=.01, jit=.008, rng=rng)
    P.door_panel(B, xform((20.45, 6.36, 0), 0) @ xform((0, 0, 0), 0, 0, -.1), rng)
    S.collide((20.45, 6.1, 0), (21.4, 6.4, 2.0))
    P.cardboard_box(B, xform((23.9, 4.75, 0), .3), (.55, .45, .42), rng)
    P.cardboard_box(B, xform((23.95, 4.78, .43), -.2), (.4, .35, .25), rng, open_=False)
    S.collide((23.6, 4.4, 0), (24.4, 5.05, .7))
    P.bucket(B, (22.9, 5.55, 0), rng)
    P.mound(B, 22.8, 5.85, .9, .55, .2, rng, n=45, mat="rubble")
    full = (18.5, 24.3, 4.45, 6.35)
    P.scatter_debris(B, full, 420, rng, edge_bias=True, smax=.09)
    P.litter(B, full, 70, rng)
    P.bottles_cans(B, full, 16, rng)
    P.planks_scatter(B, (19.0, 23.0, 4.6, 6.0), 7, rng)
    P.dead_leaves(B, full, 160, rng, clumps=[(22.7, 5.6, .4), (20, 4.6, .3)])
    P.weeds(B, 22.95, 5.6, .25, 12, rng, h=.3)
    P.ivy(B, (22.6, 6.4, 2.95), (0, -1, 0), (1, 0, 0), rng, length=1.7, vines=4, leaves=40)
    for a, b in (((18.5, 6.3, 2.9), (21, 4.6, 2.85)), ((22.8, 5.9, 2.95), (22.3, 5.0, 1.2))):
        P.cable(B, a, b, .3, rng)
    for n, x, y in (("sheet_03", 19.6, 5.1), ("floor_02", 21.8, 5.4), ("sheet_01", 23.0, 4.8)):
        S.fd(n, x, y, scale=.8)


# ------------------------------------------------------------------ outside
def outside(S):
    B, rng = S.B, S.rng
    ext = {"exterior": True}
    # ground with a hole under the building footprint not needed: it sits below the floors
    B.grid("ground_exterior", 24, 24, lambda u, v: (-60 + u * 140, -50 + v * 120, -.09 + .02 * fbm(u * 40, v * 40, 0)), **ext)

    def facade(face_axis, at, u0, u1, h, nsign):
        def p(u, z, d):
            return V((at + d * nsign, u, z)) if face_axis == 'x' else V((u, at + d * nsign, z))

        def q(mat, ua, ub, za, zb, d):
            pts = [p(ua, za, d), p(ub, za, d), p(ub, zb, d), p(ua, zb, d)]
            if (pts[1] - pts[0]).cross(pts[3] - pts[0]).dot(p(0, 0, 1) - p(0, 0, 0)) < 0:
                pts.reverse()
            B.add(mat, pts, [(0, 1, 2, 3)], **ext)
        q("facade_exterior", u0, u1, 0, h, 0)
        u = u0 + 1.2
        while u < u1 - 2:
            z = 1.2
            while z < h - 1.8:
                q("charred", u, u + 1.1, z, z + 1.5, .02)
                q("concrete_wall", u - .08, u + 1.18, z - .1, z, .06)
                q("painted_metal#6f6a5c", u + .53, u + .57, z, z + 1.5, .04)
                q("painted_metal#6f6a5c", u, u + 1.1, z + .9, z + .94, .04)
                z += 2.6
            u += 2.8
        lo, hi = p(u0, h, -.3), p(u1, h + .25, .12)
        B.box("concrete_wall", tuple(map(min, lo, hi)), tuple(map(max, lo, hi)), **ext)
    facade('x', -27.0, -6, 34, 6.5, 1)
    facade('x', -34.0, -30, -5, 8.0, 1)
    facade('y', -19.0, -14, 30, 6.0, 1)
    facade('y', 27.0, -20, 34, 10.0, -1)
    facade('x', 33.0, -16, 26, 9.0, -1)
    # corrugated fence and yard junk
    y = -7.0
    while y < 20:
        corrugated(B, xform((-8.0 + rng.uniform(-.1, .1), y, -.08), PI / 2 + rng.uniform(-.02, .02)), 1.0, rng.uniform(1.5, 1.95), rng, back=False) if rng.random() > .1 else None
        B.box("wood_planks#4a3826", (-8.12, y - .05, -.08), (-8.02, y + .05, 1.75), **ext)
        y += 1.02
    for x in range(-7, 24, 3):
        B.tube("rust_metal", [(x, -9, -.1), (x, -9, 1.6)], .04, seg=5, **ext)
    for z in (.5, 1.0, 1.5):
        B.tube("rust_metal", [(-8, -9, z), (23, -9, z)], .012, seg=4, caps=False, **ext)
    for rect, n, h in (((-7.8, -.6, -1, 18), 170, .55), ((-1, 20, -8, -.7), 150, .5), ((-24, -9, -10, 25), 90, .6)):
        for _ in range(n // 8):
            x, y = P.inrect(rng, rect)
            P.weeds(B, x, y, .5, 9, rng, z=-.08, h=h)
    for _ in range(60):
        x, y = rng.uniform(-7.5, -.9), rng.uniform(-1, 13)
        B.chunk(rng.choice(("brick_red", "rubble", "concrete_wall")), (rng.uniform(.1, .4), rng.uniform(.1, .3), rng.uniform(.06, .2)), (x, y, 0), rng, **ext)
    for x, y, w in ((-5.2, 9.5, 1), (-6.6, 2.0, 1)):
        P.pallet(B, xform((x, y, -.07), rng.uniform(0, 3)), rng)
        P.barrel(B, xform((x + 1.1, y + .4, -.08)), rng, burnt=False)
    # a bare tree silhouette
    def branch(p, d, L, r, depth):
        q = p + d * L
        B.tube("charred#3a3028", [p, p.lerp(q, .5) + V((rng.uniform(-.1, .1), rng.uniform(-.1, .1), 0)) * L, q], [r, r * .85, r * .65], seg=5 if depth > 1 else 3, caps=False, **ext)
        if depth:
            for _ in range(3):
                nd = (d + V((rng.uniform(-.9, .9), rng.uniform(-.9, .9), rng.uniform(-.2, .7)))).normalized()
                branch(q, nd, L * .7, r * .6, depth - 1)
    branch(V((-15, 16, -.1)), V((0, 0, 1)), 2.6, .22, 4)
    branch(V((20, -14, -.1)), V((0, 0, 1)), 2.4, .2, 4)


# ---------------------------------------------------------------------- build
def build(tex_dir=None):
    S = Scene(tex_dir)
    noise.seed_set(7)
    walls(S)
    floors_ceilings(S)
    structure(S)
    stairs_mezz(S)
    hall(S)
    side_room(S)
    corridor(S)
    outside(S)
    S.B.realise()
    if os.environ.get("SCENE_DEBUG"):
        for p in S.problems:
            print("decal overlap/bounds:", p)
    probes = [
        {"pos": (3.5, 6.0, 1.7), "box_min": (0, 0, 0), "box_max": (18, 12, 4.2)},
        {"pos": (12.8, 4.2, 1.7), "box_min": (0, 0, 0), "box_max": (18, 12, 4.2)},
        {"pos": (15.6, 9.6, 1.2), "box_min": (13.5, 7.8, 0), "box_max": (18, 12, 2.0)},
        {"pos": (3.4, 14.6, 1.6), "box_min": (0, 12.4, 0), "box_max": (7, 17.4, 3.2)},
        {"pos": (21.2, 5.4, 1.6), "box_min": (18.4, 4.4, 0), "box_max": (24.4, 6.4, 3.0)},
    ]
    shots = [
        {"name": "hero_west", "pos": (15.2, 3.4, 1.65), "look": (2.0, 7.0, 1.4)},
        {"name": "sofa_window", "pos": (6.2, 10.4, 1.6), "look": (.5, 6.0, 1.2)},
        {"name": "collapse", "pos": (11.8, 7.0, 1.65), "look": (6.5, 3.8, 1.8)},
        {"name": "graffiti_east", "pos": (10.0, 6.6, 1.65), "look": (18.0, 4.4, 1.5)},
        {"name": "breach", "pos": (10.6, 5.2, 1.6), "look": (15.0, .0, 1.1)},
        {"name": "living", "pos": (5.6, 12.75, 1.65), "look": (2.6, 16.6, .5)},
        {"name": "living_back", "pos": (1.4, 14.2, 1.55), "look": (6.2, 16.0, .6)},
        {"name": "corridor", "pos": (17.0, 5.35, 1.6), "look": (24.0, 5.45, 1.25)},
        {"name": "mezzanine", "pos": (14.6, 11.2, 3.85), "look": (4.0, 4.0, 1.2)},
        {"name": "stairs", "pos": (8.2, 8.6, 1.65), "look": (13.8, 11.2, 1.7)},
    ]
    return {"colliders": S.col, "decals": S.decals, "spawn": {"pos": (15.2, 3.6, 0.0), "look": (3.0, 7.0, 1.4)},
            "probes": probes, "shots": shots}

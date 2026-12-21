"""Architecture: walls with openings and fallen plaster, brickwork, windows, slabs, stairs."""
import math
import random
from mathutils import Vector, Matrix
from geo import V, xform, fbm

BW, BH = 0.225, 0.075


class Wall:
    """Vertical wall. origin = (x,y) of u=0 on the centre line, axis 'x' or 'y'.

    sides: {+1: face spec, -1: face spec}; side sign is along the +normal
    (+Y for axis x, +X for axis y). Spec = (base_material, plaster_material|None,
    plaster_amount 0..1, lower_material|None).
    """

    def __init__(self, axis, at, u0, u1, h, th, sides, openings=(), ext=(), z0=0.0):
        self.axis, self.at, self.u0, self.u1, self.h, self.th = axis, at, u0, u1, h, th
        self.sides, self.openings, self.ext, self.z0 = sides, list(openings), ext, z0
        self.forced = {1: [], -1: []}

    def p(self, u, z, off):
        """off = signed distance from centre line along the +normal."""
        return V((u, self.at + off, z)) if self.axis == 'x' else V((self.at + off, u, z))

    def quad(self, B, mat, pts_uz, s, off, **kw):
        pts = [self.p(u, z, off) for u, z in pts_uz]
        n = self.p(0, 0, s) - self.p(0, 0, 0)
        nn = V((0, 0, 0))
        for i in range(len(pts)):
            nn += pts[i].cross(pts[(i + 1) % len(pts)])
        if nn.dot(n) < 0:
            pts.reverse()
        B.add(mat, pts, [tuple(range(len(pts)))], **kw)

    def cells(self):
        us = sorted({self.u0, self.u1, *[c for o in self.openings for c in o[:2]]})
        zs = sorted({self.z0, self.h, *[c for o in self.openings for c in o[2:4]]})
        us = [u for u in us if self.u0 <= u <= self.u1]
        zs = [z for z in zs if self.z0 <= z <= self.h]
        solid = {}
        for i in range(len(us) - 1):
            for j in range(len(zs) - 1):
                cu, cz = (us[i] + us[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
                solid[i, j] = not any(o[0] < cu < o[1] and o[2] < cz < o[3] for o in self.openings)
        return us, zs, solid

    def build(self, B, rng):
        us, zs, solid = self.cells()
        h = self.th / 2
        for s, spec in self.sides.items():
            base, plaster, amount, lower = spec
            flags = {"exterior": True} if s in self.ext else {}
            for i in range(len(us) - 1):
                for j in range(len(zs) - 1):
                    if not solid[i, j]:
                        continue
                    z0, z1 = zs[j], zs[j + 1]
                    parts = [(z0, z1, base)]
                    if lower and z0 < 1.3:
                        parts = [(z0, min(z1, 1.3), lower)] + ([(1.3, z1, base)] if z1 > 1.3 else [])
                    for a, b, mat in parts:
                        self.quad(B, mat, [(us[i], a), (us[i + 1], a), (us[i + 1], b), (us[i], b)], s, s * h, **flags)
            if plaster:
                self.plaster(B, s, plaster, amount, rng)
        # reveals / caps along every solid-empty boundary
        reveal = next(iter(self.sides.values()))[0]
        ni, nj = len(us) - 1, len(zs) - 1
        for i in range(ni):
            for j in range(nj):
                if not solid[i, j]:
                    continue
                a, b, c, d = us[i], us[i + 1], zs[j], zs[j + 1]
                edges = []
                if not solid.get((i - 1, j), False):
                    edges.append(((a, c), (a, d), (-1, 0)))
                if not solid.get((i + 1, j), False):
                    edges.append(((b, c), (b, d), (1, 0)))
                if not solid.get((i, j - 1), False) and c > self.z0:
                    edges.append(((a, c), (b, c), (0, -1)))
                if not solid.get((i, j + 1), False):
                    edges.append(((a, d), (b, d), (0, 1)))
                for p0, p1, (du, dz) in edges:
                    pts = [self.p(*p0, -h), self.p(*p1, -h), self.p(*p1, h), self.p(*p0, h)]
                    n = self.p(du, dz, 0) - self.p(0, 0, 0)
                    if (pts[1] - pts[0]).cross(pts[3] - pts[0]).dot(n) < 0:
                        pts.reverse()
                    B.add(reveal, pts, [(0, 1, 2, 3)])

    # raised plaster sheet with ragged contour (marching squares)
    def plaster(self, B, s, mat, amount, rng):
        step = 0.14
        h = self.th / 2
        off, lip = s * (h + 0.018), s * h
        nu = max(1, int((self.u1 - self.u0) / step))
        nz = max(1, int((self.h - self.z0) / step))
        du, dz = (self.u1 - self.u0) / nu, (self.h - self.z0) / nz
        seed = rng.uniform(0, 90)

        def field(u, z):
            f = fbm(u * 0.75 + seed, z * 0.95, seed * .37, 5) * 0.8 + amount - 0.5
            f += 0.18 * min(z - self.z0 - 0.7, 0.6)  # falls off near floor
            for (a, b, c, d, v) in self.forced[s]:
                dist = max(a - u, u - b, c - z, z - d)
                if dist <= 0.04:
                    f = 1.0 if v else -1.0
                elif dist < 0.3:
                    f = f + (0.5 if v else -0.5) * (1 - dist / 0.3)
            return f

        def inside_open(u0, u1, z0, z1):
            return any(o[0] < u1 - 1e-3 and o[1] > u0 + 1e-3 and o[2] < z1 - 1e-3 and o[3] > z0 + 1e-3
                       for o in self.openings)

        # snap grid lines to opening edges so that plaster meets reveals exactly
        ul = [self.u0 + i * du for i in range(nu + 1)]
        zl = [self.z0 + j * dz for j in range(nz + 1)]
        for o in self.openings:
            for lines, vals in ((ul, o[:2]), (zl, o[2:4])):
                for v in vals:
                    k = min(range(len(lines)), key=lambda k: abs(lines[k] - v))
                    if 0 < k < len(lines) - 1:
                        lines[k] = v
        val = [[field(u, z) for z in zl] for u in ul]
        full_rows = []
        for j in range(nz):
            run = None
            for i in range(nu):
                a, b, c, d = ul[i], ul[i + 1], zl[j], zl[j + 1]
                corners = [((a, c), val[i][j]), ((b, c), val[i + 1][j]),
                           ((b, d), val[i + 1][j + 1]), ((a, d), val[i][j + 1])]
                op = inside_open(a, b, c, d)
                full = not op and all(v > 0 for _, v in corners)
                if full:
                    if run is None:
                        run = i
                    continue
                if run is not None:
                    full_rows.append((run, i, j))
                    run = None
                if op or not any(v > 0 for _, v in corners):
                    continue
                poly, cut = [], []
                for k in range(4):
                    (p0, v0), (p1, v1) = corners[k], corners[(k + 1) % 4]
                    if v0 > 0:
                        poly.append(p0)
                    if (v0 > 0) != (v1 > 0):
                        t = v0 / (v0 - v1)
                        q = (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
                        poly.append(q)
                        cut.append(q)
                if len(poly) >= 3:
                    self.quad(B, mat, poly, s, off)
                if len(cut) == 2:  # broken edge lip
                    q0, q1 = cut
                    cen = V((sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)))
                    pts = [self.p(*q0, lip), self.p(*q1, lip), self.p(*q1, off), self.p(*q0, off)]
                    d2 = (V(q0) + V(q1)) / 2 - cen
                    n = self.p(d2.x, d2.y, 0) - self.p(0, 0, 0)
                    if (pts[1] - pts[0]).cross(pts[3] - pts[0]).dot(n) < 0:
                        pts.reverse()
                    B.add("plaster_dirty", pts, [(0, 1, 2, 3)])
            if run is not None:
                full_rows.append((run, nu, j))
        # merge identical runs vertically
        full_rows.sort()
        k = 0
        while k < len(full_rows):
            i0, i1, j0 = full_rows[k]
            j1 = j0
            while k + 1 < len(full_rows) and full_rows[k + 1] == (i0, i1, j1 + 1):
                j1 += 1
                k += 1
            k += 1
            self.quad(B, mat, [(ul[i0], zl[j0]), (ul[i1], zl[j0]), (ul[i1], zl[j1 + 1]), (ul[i0], zl[j1 + 1])], s, off)


def brick_patch(B, wall, u0, u1, z0, z1, hole, rng, mat="brick_red"):
    """Fill rect of a wall with individual bricks, omitting those where hole(u,z) is true."""
    j = 0
    z = z0
    while z < z1 - 1e-3:
        u = u0 - (BW / 2 if j % 2 else 0)
        while u < u1 - 1e-3:
            a, b = max(u, u0), min(u + BW, u1)
            u += BW
            if b - a < 0.04:
                continue
            cu, cz = (a + b) / 2, z + BH / 2
            if hole(cu, cz):
                continue
            edge = any(hole(cu + du, cz + dz) for du, dz in ((-.2, 0), (.2, 0), (0, -.09), (0, .09)))
            depth = wall.th + 0.004
            off = 0.0
            yaw = 0.0
            if edge:
                depth *= rng.uniform(0.55, 1.05)
                off = rng.uniform(-.06, .06)
                yaw = rng.uniform(-.07, .07)
            c = wall.p(cu, cz, off)
            size = (b - a, depth, BH) if wall.axis == 'x' else (depth, b - a, BH)
            B.bbox(mat, size, xform(c, yaw), bev=0.007, jit=0.006 if edge else 0.0015, rng=rng)
        z += BH
        j += 1


def window(B, wall, o, rng, inner=1, glass_p=0.45, cols=4, rows=5, missing=0.12, sill=True, mat="rust_metal"):
    """Steel framed multi-pane window in opening o=(u0,u1,z0,z1)."""
    u0, u1, z0, z1 = o[:4]
    off = -inner * wall.th * 0.18
    t = 0.035

    def bar(a, b, r, bend=0.0):
        pa, pb = wall.p(a[0], a[1], off), wall.p(b[0], b[1], off)
        if bend:
            mid = pa.lerp(pb, .5) + (wall.p(0, 0, 1) - wall.p(0, 0, 0)) * bend
            B.tube(mat, [pa, mid, pb], r, seg=4, smooth=False)
        else:
            B.tube(mat, [pa, pb], r, seg=4, smooth=False)
    for a, b in (((u0, z0 + t / 2), (u1, z0 + t / 2)), ((u0, z1 - t / 2), (u1, z1 - t / 2)),
                 ((u0 + t / 2, z0), (u0 + t / 2, z1)), ((u1 - t / 2, z0), (u1 - t / 2, z1))):
        bar(a, b, t * 0.9)
    du, dz = (u1 - u0) / cols, (z1 - z0) / rows
    gone = set()
    for i in range(cols):
        for j in range(rows):
            if rng.random() < missing:
                gone.add((i, j))
    for i in range(1, cols):
        for j in range(rows):
            u = u0 + i * du
            if (i, j) in gone and (i - 1, j) in gone:
                if rng.random() < .6:  # broken stub
                    bar((u, z0 + j * dz), (u + rng.uniform(-.1, .1), z0 + (j + .4) * dz), .014, rng.uniform(-.12, .12))
                continue
            bar((u, z0 + j * dz), (u, z0 + (j + 1) * dz), .016)
    for j in range(1, rows):
        for i in range(cols):
            if (i, j) in gone and (i, j - 1) in gone:
                continue
            bar((u0 + i * du, z0 + j * dz), (u0 + (i + 1) * du, z0 + j * dz), .016)
    # glass: whole grimy panes and jagged remnants
    for i in range(cols):
        for j in range(rows):
            if (i, j) in gone or rng.random() > glass_p:
                continue
            a, b = u0 + i * du + .02, u0 + (i + 1) * du - .02
            c, d = z0 + j * dz + .02, z0 + (j + 1) * dz - .02
            corners = [(a, c), (b, c), (b, d), (a, d)]
            kind = rng.random()
            if kind < 0.18:
                wall.quad(B, "plastic#c8d2cc", corners, inner, off, glass=True)
                continue
            for _ in range(rng.randint(1, 3)):
                k = rng.randrange(4)
                p, q, r = corners[k], corners[(k + 1) % 4], corners[(k - 1) % 4]
                f1, f2 = rng.uniform(.25, .95), rng.uniform(.25, .95)
                pts = [p, (p[0] + (q[0] - p[0]) * f1, p[1] + (q[1] - p[1]) * f1),
                       (p[0] + (r[0] - p[0]) * f2 * .5 + (q[0] - p[0]) * .2 * f1,
                        p[1] + (r[1] - p[1]) * f2 * .5 + (q[1] - p[1]) * .2 * f1),
                       (p[0] + (r[0] - p[0]) * f2, p[1] + (r[1] - p[1]) * f2)]
                wall.quad(B, "plastic#c8d2cc", pts, inner, off + rng.uniform(-.004, .004), glass=True)
    if sill:
        n = u0
        while n < u1 - .02:
            w = min(rng.uniform(.3, .7), u1 - n)
            c = wall.p(n + w / 2, z0 + 0.025, inner * (wall.th / 2 - 0.08))
            size = (w - .008, .3, .07) if wall.axis == 'x' else (.3, w - .008, .07)
            if rng.random() > .12:
                B.bbox("concrete_wall", size, xform(c, rng.uniform(-.02, .02)), bev=.012, jit=.008, rng=rng)
            n += w
    # soldier-course lintel
    n = u0 - .1
    while n < u1 + .1:
        c = wall.p(n + BH / 2, z1 + BW / 2 - .004, inner * (wall.th / 2 + .01))
        size = (BH - .006, .05, BW) if wall.axis == 'x' else (.05, BH - .006, BW)
        if rng.random() > .05:
            B.bbox("brick_red", size, xform(c + V((0, 0, rng.uniform(-.012, .004)))), bev=.006, jit=.004, rng=rng)
        n += BH


def ragged_jamb(B, wall, o, rng, count=26, side=1):
    """Exposed / protruding bricks around an opening so the silhouette is broken."""
    u0, u1, z0, z1 = o[:4]
    for _ in range(count):
        u = rng.choice((u0, u1))
        z = rng.uniform(z0, z1)
        z = math.floor(z / BH) * BH + BH / 2
        du = (rng.uniform(-.09, .03)) * (1 if u == u1 else -1)
        c = wall.p(u + du, z, side * (wall.th / 2 - .07 + rng.uniform(0, .05)))
        L = rng.uniform(.1, .22)
        size = (L, .14, BH - .006) if wall.axis == 'x' else (.14, L, BH - .006)
        B.bbox("brick_red", size, xform(c), bev=.007, jit=.01, rng=rng)


def slab_with_holes(B, mat, x0, x1, y0, y1, z, hole, step, down, rng, flags=None, thick=0.0, edge_mat="rubble"):
    """Horizontal slab surface on a grid; cells where hole(x,y) are omitted. Ragged edges."""
    flags = flags or {}
    nx, ny = int(math.ceil((x1 - x0) / step)), int(math.ceil((y1 - y0) / step))
    dx, dy = (x1 - x0) / nx, (y1 - y0) / ny
    keep = {(i, j): not hole(x0 + (i + .5) * dx, y0 + (j + .5) * dy) for i in range(nx) for j in range(ny)}

    def is_edge(i, j):
        nb = [keep.get((a, b)) for a in (i - 1, i) for b in (j - 1, j)]
        return False in nb and True in nb

    def vert(i, j):
        x, y = x0 + i * dx, y0 + j * dy
        if not is_edge(i, j):
            return x, y
        # smooth the stair-stepped outline, then roughen it
        sx, sy, n = x * 2, y * 2, 2
        for a, b in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
            if is_edge(a, b):
                sx, sy, n = sx + x0 + a * dx, sy + y0 + b * dy, n + 1
        sx, sy = sx / n, sy / n
        return (sx + fbm(x * 3, y * 3, 2.2) * step * .45, sy + fbm(x * 3, y * 3, 7.7) * step * .45)

    def face(pts, m):
        B.add(mat, pts, [(3, 2, 1, 0) if down else (0, 1, 2, 3)], **flags)
    for j in range(ny):
        i = 0
        while i < nx:
            if not keep[i, j]:
                i += 1
                continue

            def ragged(a):
                return any(keep.get((a + s, j + t)) is False for s in (-1, 0, 1) for t in (-1, 0, 1))
            k = i + 1
            if not ragged(i):
                while k < nx and keep[k, j] and not ragged(k):
                    k += 1
            a, b, c, d = vert(i, j), vert(k, j), vert(k, j + 1), vert(i, j + 1)
            face([(*a, z), (*b, z), (*c, z), (*d, z)], mat)
            i = k
    if thick:
        z2 = z + thick if down else z - thick
        for (i, j), k in keep.items():
            if not k:
                continue
            for (ni, nj, e0, e1) in ((i - 1, j, (i, j + 1), (i, j)), (i + 1, j, (i + 1, j), (i + 1, j + 1)),
                                     (i, j - 1, (i, j), (i + 1, j)), (i, j + 1, (i + 1, j + 1), (i, j + 1))):
                if keep.get((ni, nj)) is False:
                    a, b = vert(*e0), vert(*e1)
                    lo, hi = min(z, z2), max(z, z2)
                    B.add(edge_mat, [(*a, lo), (*b, lo), (*b, hi), (*a, hi)], [(0, 1, 2, 3)])
    return keep

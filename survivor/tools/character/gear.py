"""Boots and equipment: procedural hard/soft goods fitted to the dressed body."""
import numpy as np, bpy, mathutils
from mathutils.bvhtree import BVHTree
from scipy.spatial import cKDTree
import geo
from geo import Mesh, smoothstep, fbm
from body import BI, SKEL, HEAD
from clothes import Surface, nrm

def rigid(m, bone):
    m.W = np.zeros((len(m.V), len(SKEL))); m.W[:, BI[bone]] = 1; return m
def follow(m, surf):
    m.W = surf.weights(m.V); return m
def orient(m, center=None):
    """flip faces so normals point away from the mesh centre"""
    c = m.V.mean(0) if center is None else center
    T, _ = m.tris()
    n = np.cross(m.V[T[:, 1]] - m.V[T[:, 0]], m.V[T[:, 2]] - m.V[T[:, 0]])
    if (n * (m.V[T].mean(1) - c)).sum() < 0:
        m.F = [f[::-1] for f in m.F]; m.UV = [u[::-1] for u in m.UV]
    return m

def superbox(c, half, R=None, e=.35, nu=28, nv=20, bulge=None):
    """rounded box (superellipsoid)"""
    sp = lambda a, p: np.sign(a) * np.abs(a) ** p
    ph = np.linspace(-np.pi / 2, np.pi / 2, nv)
    th = np.linspace(-np.pi, np.pi, nu, endpoint=False)
    rows = []
    for p in ph:
        cp = sp(np.cos(p), e) * (np.ones(nu))
        rows.append(np.c_[cp * sp(np.cos(th), e), np.full(nu, sp(np.sin(p), e)), cp * sp(np.sin(th), e)] * half)
    P = np.array(rows)
    if bulge is not None: P = bulge(P)
    if R is not None: P = P @ np.asarray(R).T
    return orient(geo.grid(P + c, closed_u=True))

def tube(path, rx, ry=None, up=None, n=8, caps=True):
    """swept ellipse / flat strap. rx is the width (across), ry thickness along 'up' normals"""
    path = np.asarray(path, float); m = len(path)
    ry = rx if ry is None else ry
    rows = []
    for i in range(m):
        t = nrm(path[min(i + 1, m - 1)] - path[max(i - 1, 0)])
        u = np.asarray(up[i] if up is not None and np.ndim(up) == 2 else (up if up is not None else [0, 1, .001]), float)
        u = nrm(u - t * (u @ t))
        w = np.cross(t, u)
        a = np.linspace(0, 2 * np.pi, n, endpoint=False) + np.pi / n
        e = .35 if ry < rx * .6 else 1.0
        ca, sa = np.cos(a), np.sin(a)
        rows.append(path[i] + np.outer(np.sign(ca) * np.abs(ca) ** e * rx, w) + np.outer(np.sign(sa) * np.abs(sa) ** e * ry, u))
    if caps:
        rows = [np.tile(path[0], (n, 1))] + rows + [np.tile(path[-1], (n, 1))]
    return orient(geo.grid(np.array(rows), closed_u=True), path.mean(0)) if m < 4 else geo.grid(np.array(rows), closed_u=True, flip=False)

def spline(pts, n):
    pts = np.asarray(pts, float)
    P = np.vstack([2 * pts[0] - pts[1], pts, 2 * pts[-1] - pts[-2]])
    out = []
    for s in np.linspace(0, len(pts) - 1, n):
        i = min(int(s), len(pts) - 2); t = s - i
        a, b, c, d = P[i:i + 4]
        out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return np.array(out)

def strap(surf, pts, width, thick, lift, n=40, free=None):
    """a flat webbing strap lying on a garment surface"""
    P = spline(pts, n)
    Q, N = [], []
    for i, p in enumerate(P):
        loc, nn = surf.nearest(p)
        if free is not None and free[0] <= i / (n - 1) <= free[1]:
            Q.append(p); N.append(nn)
        else:
            Q.append(loc + nn * lift); N.append(nn)
    Q, N = np.array(Q), np.array(N)
    for _ in range(3):
        Q[1:-1] = (Q[:-2] + 2 * Q[1:-1] + Q[2:]) / 4
        N[1:-1] = (N[:-2] + 2 * N[1:-1] + N[2:]) / 4
    for i in range(n):
        loc, nn = surf.nearest(Q[i])
        sd = (Q[i] - loc) @ nn
        if sd < thick + .002: Q[i] += nn * (thick + .002 - sd)
    return follow(tube(Q, width / 2, thick / 2, up=nrm(N), n=8), surf), Q, nrm(N)

def buckle(c, normal, along, w=.038, h=.03, bar=.0045):
    n = nrm(normal); a = nrm(along - n * (along @ n)); s = np.cross(n, a)
    pts = [c + s * x * w / 2 + a * y * h / 2 for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    parts = [tube([pts[i], (pts[i] + pts[(i + 1) % 4]) / 2, pts[(i + 1) % 4]], bar / 2, up=n, n=6) for i in range(4)]
    parts.append(tube([c - s * w / 2, c, c + s * w / 2], bar / 2.5, up=n, n=6))
    return geo.merge(parts)

# ------------------------------------------------------------------ boots
def boots(body):
    out = dict(leather=[], sole=[], laces=[], metal=[])
    V = body.mesh.V
    for side, k in ((1, 'l'), (-1, 'r')):
        foot = V[(V[:, 0] * side > 0) & (V[:, 1] < .115)]
        ball = HEAD['ball_' + k]; ank = HEAD['foot_' + k]; knee = HEAD['calf_' + k]
        z0, z1 = foot[:, 2].min() - .010, foot[:, 2].max() + .014
        zs = np.linspace(0, 1, 30)
        zs = z0 + (z1 - z0) * (.5 - .5 * np.cos(zs * np.pi)) * .5 + (z1 - z0) * zs * .5
        cx, hw, ht = [], [], []
        for z in zs:
            sl = foot[np.abs(foot[:, 2] - z) < .016]
            if len(sl) < 3: sl = foot[np.argsort(np.abs(foot[:, 2] - z))[:12]]
            cx.append((sl[:, 0].min() + sl[:, 0].max()) / 2)
            hw.append((sl[:, 0].max() - sl[:, 0].min()) / 2 + .010)
            ht.append(min(sl[:, 1].max() + .012, .125))
        cx, hw, ht = map(np.array, (cx, hw, ht))
        for a in (cx, hw, ht):
            for _ in range(4): a[1:-1] = (a[:-2] + 2 * a[1:-1] + a[2:]) / 4
        cap = smoothstep(0, .045, zs - z0) ** .5 * smoothstep(0, .05, z1 - zs) ** .5
        hw = np.maximum(hw, .030) * (.25 + .75 * cap)
        ht = np.where(zs > ball[2] - .02, np.maximum(ht, .068), ht)
        ht = .024 + (ht - .024) * (.35 + .65 * cap)
        nu = 30
        rows = []
        a = np.linspace(0, 2 * np.pi, nu, endpoint=False)
        for z, c, w, h in zip(zs, cx, hw, ht):
            ca, sa = np.cos(a), np.sin(a)
            x = c + w * np.sign(ca) * np.abs(ca) ** .75
            y = np.where(sa >= 0, .032 + (h - .032) * np.abs(sa) ** .8, .032 - .008 * np.abs(sa) ** .3)
            rows.append(np.c_[x, y, np.full(nu, z)])
        rows = [np.tile(rows[0].mean(0), (nu, 1))] + rows + [np.tile(rows[-1].mean(0), (nu, 1))]
        vamp = orient(geo.grid(np.array(rows), closed_u=True))
        # ankle shaft
        ys = np.linspace(.065, .255, 18)
        axis = nrm(knee - ank)
        rows = []
        a = np.linspace(0, 2 * np.pi, nu, endpoint=False)
        for j, y in enumerate(ys):
            c = ank + axis * ((y - ank[1]) / axis[1])
            sl = V[(V[:, 0] * side > 0) & (np.abs(V[:, 1] - y) < .012)]
            rx = max((sl[:, 0].max() - sl[:, 0].min()) / 2 + .013, .058)
            zf, zb = sl[:, 2].max() + .016, sl[:, 2].min() - .012
            cz, rz = (zf + zb) / 2, max((zf - zb) / 2, .062)
            cxx = (sl[:, 0].max() + sl[:, 0].min()) / 2
            collar = .006 * smoothstep(.228, .25, y)
            wr = .0032 * np.sin(y * 190 + np.sin(a * 2 + side) * 2) * smoothstep(.08, .1, y) * smoothstep(.17, .13, y)
            rows.append(np.c_[cxx + (rx + collar + wr) * np.cos(a), np.full(nu, y) + .012 * smoothstep(.2, .255, y) * -np.sin(a),
                              cz + (rz + collar + wr) * np.sin(a)])
        top = rows[-1]; c = top.mean(0)
        rows += [top + (c - top) * .1 + [0, .004, 0], top + (c - top) * .16 - [0, .016, 0]]
        shaft = orient(geo.grid(np.array(rows), closed_u=True), np.array([ank[0], .15, ank[2]]))
        boot = geo.merge([vamp, shaft])
        def weigh(m):
            P = m.V
            m.W = np.zeros((len(P), len(SKEL)))
            b = smoothstep(ball[2] - .025, ball[2] + .025, P[:, 2])
            c = smoothstep(ank[1] + .0, ank[1] + .10, P[:, 1])
            m.W[:, BI['ball_' + k]] = b * (1 - c)
            m.W[:, BI['foot_' + k]] = (1 - b) * (1 - c)
            m.W[:, BI['calf_' + k]] = c
            return m
        out['leather'].append(weigh(boot))
        # sole with welt and lugs
        za = np.linspace(z0 - .004, z1 + .004, 36)
        w = np.interp(za, zs, hw) + .006
        cc = np.interp(za, zs, cx)
        end = np.clip(np.minimum(za - za[0], za[-1] - za) / .045, 0, 1) ** .45
        w = w * (.3 + .7 * end)
        left = np.c_[cc - w, za]; right = np.c_[cc + w, za]
        outline = np.vstack([right, left[::-1]])
        no = len(outline)
        def ring(y, grow, lug=0):
            c2 = outline.mean(0)
            tg = np.roll(outline, -1, 0) - np.roll(outline, 1, 0)
            d = nrm(np.c_[tg[:, 1], -tg[:, 0]])
            if ((outline - outline.mean(0)) * d).sum() < 0: d = -d
            ends = smoothstep(.02, .06, np.minimum(outline[:, 1] - za[0], za[-1] - outline[:, 1]))[:, None]
            o = outline + d * (grow * (.3 + .7 * ends) + lug * ((np.arange(no) % 4) < 2)[:, None] * ends)
            toe = smoothstep(z1 - .07, z1 + .01, o[:, 1]) * .006
            return np.c_[o[:, 0], y + toe * (1 if y < .03 else .5), o[:, 1]]
        rows = [ring(.0, -.02), ring(.0, -.004, .002), ring(.011, .0, .003), ring(.014, -.003), ring(.024, .0), ring(.030, .002), ring(.034, -.004), ring(.034, -.03)]
        sole = orient(geo.grid(np.array(rows), closed_u=True), np.array([ank[0], .015, (z0 + z1) / 2]))
        out['sole'].append(weigh(sole))
        # laces and eyelets
        T, _ = boot.tris()
        bvh = BVHTree.FromPolygons([mathutils.Vector(v) for v in boot.V], T.tolist())
        def on(p):
            loc, n, _, _ = bvh.find_nearest(mathutils.Vector(p))
            loc, n = np.array(loc), np.array(n)
            return loc + n * (.0028 if n @ (loc - np.array([ank[0], loc[1], ank[2]])) > 0 else -.0028)
        anchors = []
        for i, t in enumerate(np.linspace(0, 1, 6)):
            y = .095 + .135 * t; z = ank[2] + .12 - .02 * t if i == 0 else ank[2] + .1
            if i == 0: y = .085
            row = []
            for sx in (-1, 1):
                h = bvh.ray_cast(mathutils.Vector((ank[0] + sx * .022, y, .4)), mathutils.Vector((0, 0, -1)))
                p = np.array(h[0]) if h[0] is not None else np.array([ank[0] + sx * .022, y, ank[2] + .06])
                row.append(p + [0, 0, .003])
                out['metal'].append(weigh(buckle(row[-1], np.array([sx * .3, .1, 1.0]), np.array([0, 1.0, 0]), .0085, .0085, .0028)))
            anchors.append(row)
        for i in range(5):
            for s0, s1 in ((0, 1), (1, 0)):
                a0, a1 = anchors[i][s0], anchors[i + 1][s1]
                pts = [on(a0 + (a1 - a0) * t) for t in np.linspace(0, 1, 7)]
                out['laces'].append(weigh(tube(pts, .0022, n=5, up=[0, 0, 1])))
        knot = anchors[-1]
        mid = (knot[0] + knot[1]) / 2 + [0, 0, .006]
        for sx in (-1, 1):
            loop = spline([mid, mid + [sx * .03, .008, .002], mid + [sx * .028, -.012, .004], mid], 14)
            tail = spline([mid, mid + [sx * .012, -.02, .006], mid + [sx * .022, -.055, .004]], 8)
            out['laces'] += [weigh(tube(loop, .002, n=5, up=[0, 0, 1])), weigh(tube(tail, .002, n=5, up=[0, 0, 1]))]
    return {k: geo.merge(v) for k, v in out.items()}

# ------------------------------------------------------------------ equipment
def patch(surf, origin, right, up, into, w, h, depth, nu=14, nv=14, lift=.002, round_=.3):
    """a pocket / flap moulded onto a garment by projecting a rectangle along 'into'"""
    right, up, into = map(lambda v: nrm(np.array(v, float)), (right, up, into))
    U = np.linspace(-1, 1, nu); Vv = np.linspace(-1, 1, nv)
    base_ = np.zeros((nv, nu, 3)); D = np.zeros((nv, nu))
    for j, v in enumerate(Vv):
        for i, u in enumerate(U):
            uu = u * (1 - round_ * .12 * v ** 8); vv = v * (1 - round_ * .12 * u ** 8)
            p = np.array(origin, float) + right * uu * w / 2 + up * vv * h / 2
            hit = surf.ray(p - into * .25, into)
            if hit is None: hit, _ = surf.nearest(p)
            base_[j, i] = hit
            edge = min(1 - abs(u), 1 - abs(v))
            D[j, i] = lift + depth * smoothstep(0, .32, edge) * (1 - .25 * v) if edge > 0 else -.003
    z = base_ @ into
    for _ in range(3):
        z[1:-1] = np.minimum(z[1:-1], (z[:-2] + 2 * z[1:-1] + z[2:]) / 4)
        z[:, 1:-1] = np.minimum(z[:, 1:-1], (z[:, :-2] + 2 * z[:, 1:-1] + z[:, 2:]) / 4)
    base_ += into * (z - base_ @ into)[..., None]
    P = base_ - into * D[..., None]
    m = geo.grid(P)
    T, _ = m.tris()
    n = np.cross(m.V[T[:, 1]] - m.V[T[:, 0]], m.V[T[:, 2]] - m.V[T[:, 0]]).sum(0)
    if n @ into > 0: m.F = [f[::-1] for f in m.F]; m.UV = [u[::-1] for u in m.UV]
    return follow(m, surf)

def pockets(jacket, legs):
    J, L = Surface(jacket), Surface(legs)
    cloth_j, cloth_l, metal, zipper = [], [], [], []
    for sx in (-1, 1):
        for y, h, d in ((1.335, .105, .012), (1.075, .12, .016)):
            x = sx * (.098 if y > 1.2 else .10)
            cloth_j.append(patch(J, (x, y - .008, .1), (1, 0, 0), (0, 1, 0), (-sx * .12, 0, -1), .10, h, d))
            flap = patch(J, (x, y + h / 2 - .014, .1), (1, 0, 0), (0, 1, 0), (-sx * .12, 0, -1), .108, .042, .004, lift=d + .004, nv=8)
            cloth_j.append(flap)
            c = flap.V[np.argmin(np.linalg.norm(flap.V[:, :2] - [x, y + h / 2 - .022], axis=1))]
            metal.append(follow(superbox(c + [0, 0, .003], [.0075, .0075, .003], e=.9, nu=10, nv=6), J))
        # thigh cargo pockets
        hip, knee = HEAD['thigh_' + ('l' if sx > 0 else 'r')], HEAD['calf_' + ('l' if sx > 0 else 'r')]
        c = hip + (knee - hip) * .66
        o = (c[0] + sx * .05, c[1], c[2] + .02)
        into = (-sx, 0, -.25)
        fwd = (.25 * sx, 0, -1) if sx > 0 else (.25 * sx, 0, 1)
        cloth_l.append(patch(L, o, fwd, (0, 1, 0), into, .12, .16, .022))
        cloth_l.append(patch(L, (o[0], o[1] + .074, o[2]), fwd, (0, 1, 0), into, .128, .045, .005, lift=.026, nv=8))
        # reinforced knees
        cloth_l.append(patch(L, (knee[0], knee[1] - .005, .2), (1, 0, 0), (0, 1, 0), (0, 0, -1), .105, .15, .003, lift=.0015))
    # zipper along the jacket opening
    bnd = jacket.boundary()
    ids = sorted({a for a, _, _ in bnd})
    for sx in (-1, 1):
        pts = []
        for y in np.linspace(.945, 1.475, 34):
            gap = float(smoothstep(1.20, 1.47, y) * .062 - .004)
            x = sx * max(gap + .009, .006)
            h = J.ray((x, y, .5), (0, 0, -1))
            if h is not None and h[2] > .02: pts.append(h + [0, 0, .0025])
        pts = np.array(pts)
        t, Q, N = strap(J, pts, .011, .0035, .0028, n=len(pts) * 2)
        zipper.append(t)
    return geo.merge(cloth_j), geo.merge(cloth_l), geo.merge(metal), geo.merge(zipper)

def scarf(body, jacket):
    """a loosely wound shemagh / neck gaiter"""
    J = Surface(jacket, body.mesh)
    neck = HEAD['neck_01']
    nu = 72
    th = np.linspace(0, 2 * np.pi, nu, endpoint=False)
    out = []
    V = body.mesh.V
    cz = neck[2] + .005
    def body_r(y, a):
        sl = V[(np.abs(V[:, 1] - y) < .012) & (np.abs(V[:, 0]) < .1)]
        d = sl[:, [0, 2]] - [0, cz]
        ang = np.arctan2(d[:, 0], d[:, 1])
        r = np.linalg.norm(d, axis=1)
        keep = r < .11
        o = np.argsort(ang[keep])
        return np.interp(a, ang[keep][o], r[keep][o], period=2 * np.pi)
    # three overlapping rolled wraps
    for i, (y0, rad, tilt, off) in enumerate(((1.475, .021, .030, .030), (1.507, .019, .024, .016), (1.533, .014, .016, .008))):
        front = (1 + np.cos(th)) / 2
        y = y0 - tilt * front ** 2 * 1.5 + .006 * np.sin(2 * th + i * 2)
        r = np.array([body_r(min(max(yy, 1.53), 1.57), a) for yy, a in zip(y, th)])
        r = np.maximum(r, .052) + off + .012 * (1 - smoothstep(1.49, 1.53, y))
        P = np.c_[r * np.sin(th), y, cz + r * np.cos(th)]
        for j in range(nu):
            loc, nn = J.nearest(P[j])
            sd = (P[j] - loc) @ nn
            if sd < rad * .7: P[j] += nn * (rad * .7 - sd)
        for _ in range(4): P = (np.roll(P, 1, 0) + 2 * P + np.roll(P, -1, 0)) / 4
        a = np.linspace(0, 2 * np.pi, 14, endpoint=False)
        rows = []
        for k, aa in enumerate(a):
            radial = nrm(np.c_[np.sin(th), np.zeros(nu), np.cos(th)])
            up = np.array([0, 1.0, 0])
            fold = 1 + .22 * np.sin(3 * aa + 7 * th + i * 1.7 + 2 * np.sin(3 * th)) + .25 * (fbm(P + aa * .013, 40, 3, 5 + i) - .5)
            rows.append(P + radial * (np.cos(aa) * rad * .75 * fold)[:, None] + up * (np.sin(aa) * rad * 1.15 * fold)[:, None])
        rows.append(rows[0])
        m = orient_torus(geo.grid(np.array(rows), closed_u=True), P)
        out.append(m)
    # loose hanging end
    pts = [(.035, 1.47, .12), (.055, 1.40, .14), (.062, 1.33, .14), (.066, 1.27, .14)]
    tail, _, _ = strap(J, pts, .075, .007, .012, n=18)
    out.append(tail)
    m = geo.merge([follow(o, J) for o in out])
    m.V += m.normals() * ((fbm(m.V * [1, 2, 1], 60, 3, 77) - .5) * .004)[:, None]
    return m

def orient_torus(m, ring):
    T, _ = m.tris()
    kd = cKDTree(ring)
    cen = m.V[T].mean(1)
    n = np.cross(m.V[T[:, 1]] - m.V[T[:, 0]], m.V[T[:, 2]] - m.V[T[:, 0]])
    _, i = kd.query(cen)
    if (n * (cen - ring[i])).sum() < 0:
        m.F = [f[::-1] for f in m.F]; m.UV = [u[::-1] for u in m.UV]
    return m

def equipment(body, jacket, legs):
    J = Surface(jacket); L = Surface(legs); JL = Surface(jacket, legs)
    canvas, webbing, leather, metal, plastic, roll = [], [], [], [], [], []
    def back_z(y, x=0):
        h = J.ray((x, y, -.6), (0, 0, 1))
        return h[2] if h is not None else -.13
    ys = np.linspace(1.05, 1.42, 12)
    bz = min(back_z(y, x) for y in ys for x in (-.08, 0, .08))
    # ---- backpack
    cy = 1.245; depth = .085
    c = np.array([0, cy, bz - depth + .006])
    def sag(P):
        yy = P[..., 1] / .215
        P[..., 2] *= np.where(P[..., 2] < 0, 1.0 - .22 * smoothstep(0, 1, yy), 1)
        P[..., 0] *= 1 - .12 * smoothstep(.2, 1, yy)
        d = (fbm(P + 1, 16, 3, 61) - .5) * .022 * smoothstep(.01, -.04, P[..., 2])
        P[..., 2] += d; P[..., 0] += d * .5 * np.sign(P[..., 0])
        return P
    pack = superbox(c, [.152, .215, depth], e=.42, nu=56, nv=40, bulge=sag)
    for i, p in enumerate(pack.V):                      # mould the front face onto the back
        rel = (p[2] - c[2]) / depth
        if rel > 0 and abs(p[1] - 1.24) < .2:
            h = J.ray((p[0], p[1], -.6), (0, 0, 1))
            if h is not None and h[2] < -.02:
                pack.V[i, 2] = c[2] + min(rel, 1.0) * (h[2] + .004 - c[2])
    canvas.append(pack)
    PK = Surface(rigid(pack.copy(), 'spring_backpack'))
    canvas.append(patch(PK, c + [0, -.075, -.2], (-1, 0, 0), (0, 1, 0), (0, 0, 1), .215, .19, .036, nu=22, nv=20))
    lid = patch(PK, c + [0, .125, -.2], (-1, 0, 0), (0, 1, 0), (0, 0, 1), .262, .17, .012, lift=.006, nu=22, nv=16)
    canvas.append(lid)
    for sx in (-1, 1):
        canvas.append(superbox(c + [sx * .166, -.075, -.004], [.035, .105, .058], e=.5, nu=24, nv=18))
        canvas.append(superbox(c + [sx * .168, .025, -.004], [.037, .014, .06], e=.4, nu=20, nv=8))
    CP = Surface(rigid(geo.merge([pack, lid]), 'spring_backpack'))
    for sx in (-1, 1):
        x = sx * .072
        pts = [c + [x, .235, -.02], c + [x, .17, -.12], c + [x, .06, -.13], c + [x, -.02, -.14], c + [x, -.06, -.16]]
        t, Q, N = strap(CP, pts, .021, .005, .007, n=30)
        webbing.append(t)
        metal.append(buckle(Q[-4] + N[-4] * .004, N[-4], np.array([0, 1.0, 0]), .03, .026))
        plastic.append(superbox(Q[-1] + N[-1] * .002, [.014, .018, .006], e=.5, nu=12, nv=8))
    handle = spline([c + [-.04, .205, .04], c + [-.022, .245, .035], c + [.022, .245, .035], c + [.04, .205, .04]], 16)
    webbing.append(tube(handle, .009, .004, up=[0, .2, 1]))
    # ---- bedroll strapped underneath
    br = np.array([0, cy - .262, c[2] - .005])
    nu = 40
    xs = np.r_[-.215, -.213, -.205, -.19, np.linspace(-.17, .17, 20), .19, .205, .213, .215]
    a = np.linspace(0, 2 * np.pi, nu, endpoint=False)
    rows = []
    for x in xs:
        r = .062 * (1 - .10 * smoothstep(.19, .215, abs(x)))
        for s0 in (-.115, .115): r *= 1 - .12 * np.exp(-((x - s0) / .016) ** 2)
        spiral = r + .006 * (((a - 1.0) % (2 * np.pi)) / (2 * np.pi))
        P = br + np.c_[np.full(nu, x), spiral * np.sin(a), spiral * np.cos(a)]
        P += ((fbm(P, 25, 3, 71) - .5) * .012)[:, None] * np.c_[np.zeros(nu), np.sin(a), np.cos(a)]
        rows.append(P)
    for end, x in ((0, -.215), (1, .215)):
        ring = []
        for rr, dx in ((.05, -.004), (.043, .006), (.036, -.003), (.028, .006), (.019, -.003), (.009, .004), (.0005, 0)):
            sx = -1 if end == 0 else 1
            ph = a
            ring.append(br + np.c_[np.full(nu, x - sx * dx), rr * np.sin(ph), rr * np.cos(ph)])
        rows = (ring[::-1] + rows) if end == 0 else (rows + ring)
    roll.append(orient(geo.grid(np.array(rows), closed_u=True), br))
    for sx in (-.115, .115):
        ring = [br + [sx, .0635 * np.sin(t), .0635 * np.cos(t)] for t in np.linspace(0, 2 * np.pi, 30)]
        webbing.append(tube(ring, .011, .0028, up=np.array([p - (br + [sx, 0, 0]) for p in ring]), caps=False))
        webbing.append(tube(spline([br + [sx, .064, .02], br + [sx, .11, -.005], c + [sx, -.19, -.05]], 12), .011, .003, up=[0, 0, -1]))
        metal.append(buckle(br + [sx, 0, -.067], np.array([0, 0, -1.0]), np.array([0, 1.0, 0]), .03, .022))
    for lst in (canvas,):
        for m in lst: rigid(m, 'spring_backpack')
    for m in webbing + metal + plastic: rigid(m, 'spring_backpack')
    for m in roll: rigid(m, 'spring_bedroll')
    for m in webbing[-4:] + metal[-2:]: rigid(m, 'spring_backpack')
    # ---- shoulder harness
    for sx in (-1, 1):
        x = sx * .098
        pts = [c + [sx * .07, .17, .08], (x * .95, 1.485, -.085), (x, 1.53, -.02), (x * 1.04, 1.50, .07), (x * 1.08, 1.40, .15),
               (x * 1.12, 1.29, .16), (x * 1.3, 1.20, .14), (sx * .172, 1.135, .07), (sx * .178, 1.10, -.04), c + [sx * .12, -.17, .08]]
        t, Q, N = strap(J, pts, .052, .011, .012, n=70)
        webbing.append(t)
        i = int(np.argmin(np.linalg.norm(Q - np.array([x * 1.12, 1.24, .16]), axis=1)))
        metal.append(follow(buckle(Q[i] + N[i] * .009, N[i], np.array([0, 1.0, 0]), .046, .03), J))
    t, Q, N = strap(J, [(-.108, 1.335, .16), (-.05, 1.33, .18), (0, 1.328, .18), (.05, 1.33, .18), (.108, 1.335, .16)], .018, .004, .02, n=24)
    webbing.append(t)
    plastic.append(follow(superbox(Q[14] + N[14] * .005, [.022, .014, .007], e=.5, nu=14, nv=8), J))
    # ---- utility belt over the jacket
    bm = []
    n = 90
    y = 1.005
    ring = []
    for th in np.linspace(0, 2 * np.pi, n):
        d = np.array([np.sin(th), 0, np.cos(th)])
        h = J.ray(np.array([0, y, 0]) + d * .5, -d)
        ring.append(h + d * .006 if h is not None else np.array([0, y, 0]) + d * .17)
    ring = np.array(ring)
    for _ in range(3): ring[1:-1] = (ring[:-2] + 2 * ring[1:-1] + ring[2:]) / 4
    radial = nrm(ring * [1, 0, 1])
    leather.append(follow(tube(ring, .025, .0045, up=radial, caps=False), J))
    def at(th, yy=y, out=.0):
        d = np.array([np.sin(th), 0, np.cos(th)])
        h = J.ray(np.array([0, yy, 0]) + d * .5, -d)
        h = h if h is not None else np.array([0, yy, 0]) + d * .17
        return h + d * out, d
    p, d = at(0, y, .013)
    metal.append(follow(buckle(p, d, np.array([1.0, 0, 0]), .066, .056, .007), J))
    def pouch(th, w, h, dp, yy, surf=J, mat=canvas):
        d = np.array([np.sin(th), 0, np.cos(th)]); r = np.cross([0, 1, 0], d)
        p, _ = at(th, yy, 0)
        R = np.column_stack([r, [0, 1, 0], d])
        cc = p + d * (dp + .006)
        parts = [superbox(cc, [w, h, dp], R, e=.4, nu=28, nv=18),
                 superbox(cc + [0, h * .62, 0] + d * .004, [w * 1.06, h * .42, dp * 1.06], R, e=.35, nu=28, nv=12)]
        for m in parts: mat.append(follow(m, surf))
        metal.append(follow(superbox(cc + d * (dp + .006) + [0, h * .3, 0], [.008, .008, .004], R, e=.9, nu=10, nv=6), surf))
    pouch(.62, .045, .062, .022, .985, mat=leather)
    pouch(1.12, .032, .05, .02, .99)
    pouch(-.78, .052, .056, .025, .985)
    pouch(2.6, .05, .05, .024, .98)
    # ---- water bottle on the left hip
    p, d = at(1.75, .98, .0)
    bc = p + d * .048 + [0, -.055, 0]
    prof = [(.0, .001), (.002, .034), (.012, .042), (.03, .043), (.036, .040), (.05, .043), (.16, .043), (.182, .036), (.192, .020), (.205, .019)]
    def lathe(profile, centre, n=28):
        a = np.linspace(0, 2 * np.pi, n, endpoint=False)
        rows = [centre + np.c_[r * np.cos(a), np.full(n, h), r * np.sin(a)] for h, r in profile]
        return orient(geo.grid(np.array(rows), closed_u=True))
    b0 = bc + [0, -.095, 0]
    bottle = [lathe(prof, b0)]
    for m in bottle: metal.append(rigid(m, 'spring_bottle'))
    plastic.append(rigid(lathe([(.203, .001), (.204, .024), (.232, .024), (.235, .018), (.236, .001)], b0), 'spring_bottle'))
    webbing.append(rigid(lathe([(.035, .0445), (.04, .048), (.095, .048), (.1, .0445)], b0), 'spring_bottle'))
    webbing.append(rigid(tube(spline([p + [0, .02, 0], bc + d * .03 + [0, .05, 0], b0 + d * .047 + [0, .09, 0]], 10), .014, .003, up=d), 'spring_bottle'))
    # ---- knife sheath on the right thigh
    hip, knee = HEAD['thigh_r'], HEAD['calf_r']
    axis = nrm(knee - hip)
    c0 = hip + (knee - hip) * .42
    h = L.ray(c0 + [-.4, 0, .0], (1, 0, 0))
    base_ = h + [-.017, 0, .0]
    side = np.array([-1.0, 0, 0])
    def knife(m): return rigid(m, 'spring_knife')
    sheath = spline([base_ - axis * -.0, base_ + axis * .09, base_ + axis * .185], 14)
    s = tube(sheath, .027, .012, up=side, n=10)
    leather.append(knife(s))
    grip = spline([base_ - axis * .115, base_ - axis * .055, base_ - axis * .004], 14)
    plastic.append(knife(tube(grip, .014, .011, up=side, n=10)))
    metal.append(knife(tube([base_ - axis * .004 + [0, 0, -.026], base_ - axis * .004, base_ - axis * .004 + [0, 0, .026]], .006, up=side)))
    metal.append(knife(superbox(base_ - axis * .122, [.015, .012, .015], e=.6, nu=12, nv=8)))
    for tt in (.015, .15):
        cc = base_ + axis * tt
        leg_c = hip + (knee - hip) * np.clip((cc[1] - hip[1]) / (knee[1] - hip[1]), 0, 1)
        ringp = []
        for th in np.linspace(0, 2 * np.pi, 48):
            d = np.array([np.sin(th), 0, np.cos(th)])
            hh = L.ray(leg_c + d * .13, -d)
            if hh is None or np.linalg.norm(hh - leg_c) > .125: hh = leg_c + d * .08
            ringp.append(hh + d * .004)
        ringp = np.array(ringp)
        webbing.append(follow(tube(ringp, .012, .0025, up=nrm(ringp - leg_c), caps=False), L))
    webbing.append(follow(tube(spline([base_ - axis * .0, base_ - axis * .09 + [.012, 0, 0], at(-1.5, y, .008)[0]], 16), .016, .003, up=side), JL))
    # ---- wrist watch
    el, ha = HEAD['lowerarm_l'], HEAD['hand_l']
    ax = nrm(ha - el)
    wc = el + (ha - el) * .93
    up = nrm(np.cross(ax, [0, 0, 1.0])); 
    if up[0] < 0: up = -up
    v = np.cross(ax, up)
    return dict(canvas=geo.merge(canvas), webbing=geo.merge(webbing), leather=geo.merge(leather), metal=geo.merge(metal),
                plastic=geo.merge(plastic), roll=geo.merge(roll)), (wc, ax, up, v)

def watch(wc, ax, up, v, sleeve, glove):
    S = Surface(sleeve, glove)
    def on(th, along, out):
        d = up * np.cos(th) + v * np.sin(th)
        p = wc + ax * along
        h = S.ray(p + d * .1, -d)
        h = h if h is not None and np.linalg.norm(h - p) < .07 else p + d * .036
        return h + d * out, d
    ring = [on(t, 0, .0045)[0] for t in np.linspace(0, 2 * np.pi, 36)]
    ring = np.array(ring)
    band = follow(tube(ring, .011, .0024, up=nrm(ring - wc), caps=False), S)
    p, d = on(0, 0, .009)
    R = np.column_stack([ax, d, np.cross(ax, d)])
    case = follow(superbox(p, [.021, .0065, .021], R, e=.8, nu=28, nv=12), S)
    face = follow(superbox(p + d * .0062, [.017, .0012, .017], R, e=.9, nu=28, nv=8), S)
    crown = follow(superbox(p + np.cross(ax, d) * .023, [.0035, .0035, .0035], e=.8, nu=8, nv=6), S)
    W = np.zeros((1, len(SKEL))); W[0, BI['lowerarm_l']] = 1
    for m in (band, case, face, crown): m.W = np.tile(W, (len(m.V), 1))
    return band, geo.merge([case, crown]), face

"""Eyes, cornea, teeth, tongue, eyelashes, eyebrows, hair and beard cards."""
import numpy as np, bpy, mathutils
from mathutils.bvhtree import BVHTree
import geo, base
from geo import Mesh, smoothstep, fbm
from body import BI, SKEL, MORPHS

def rigid(m, bone):
    m.W = np.zeros((len(m.V), len(SKEL))); m.W[:, BI[bone]] = 1; return m

def eyes(body):
    P, idx = body.B['P'], body.B['idx']
    balls, corneas, info = [], [], {}
    for s in 'lr':
        v = P[idx(f'helper-{s}-eye')]
        lo, hi = v.min(0), v.max(0); c = (lo + hi) / 2
        r = (hi[0] - lo[0] + hi[1] - lo[1]) / 4 * .985
        info[s] = (c, r)
        def sphere(nlat, nlon, maxang, rad):
            rows = []
            for j in range(nlat + 1):
                a = maxang * (j / nlat) + 1e-4
                rr = rad(a)
                ph = np.linspace(0, 2 * np.pi, nlon, endpoint=False)
                rows.append(c + np.c_[rr * np.sin(a) * np.cos(ph), rr * np.sin(a) * np.sin(ph), rr * np.cos(a) * np.ones(nlon)])
            m = geo.grid(np.array(rows), closed_u=True)
            m.UV = [np.clip(.5 + (m.V[f][:, :2] - c[:2]) / (2.02 * r), 0, 1) for f in m.F]
            return m
        iris = .50          # angular radius of the iris
        ball = sphere(22, 32, 2.6, lambda a: r * (1 - .055 * np.exp(-(a / .34) ** 2)))
        corn = sphere(10, 32, .72, lambda a: r * (1.008 + .075 * max(0, np.cos(min(a / iris, 1) * np.pi / 2)) ** 1.2))
        balls.append(rigid(ball, 'eye_' + s)); corneas.append(rigid(corn, 'eye_' + s))
    return geo.merge(balls), geo.merge(corneas), info

def helper_part(body, names, bone='head'):
    B = body.B
    F, UV = [], []
    for f, g in zip(B['faces'], B['groups']):
        if g in names:
            F.append([i for i, _ in f]); UV.append(B['vt'][[t for _, t in f]])
    if not F:
        return None
    n = len(B['P'])
    M = {}
    for name, parts in MORPHS.items():
        d = np.zeros((n, 3))
        for t, k in parts: d += k * base.target('expression/units/caucasian/' + t, n) * B['scale']
        M[name] = d
    m = Mesh(B['P'].copy(), F, UV, None, M)
    m.W = np.zeros((n, len(SKEL))); m.W[:, BI[bone]] = 1
    return m.compact()

def teeth(body):
    up = helper_part(body, ['helper-upper-teeth'])
    lo = helper_part(body, ['helper-lower-teeth'])
    tongue = helper_part(body, ['helper-tongue'])
    parts = [p.subdivide() for p in (up, lo, tongue) if p is not None]
    for p in parts: p.V[:, 2] -= .0025
    return geo.merge(parts)

def lashes(body):
    P, idx, vg = body.B['P'], body.B['idx'], body.B['vg']
    out = []
    for s in 'lr':
        for k in (1, 2):
            g = f'helper-{s}-eyelashes-{k}'
            faces = [[i for i, _ in f] for f, gr in zip(body.B['faces'], body.B['groups']) if gr == g]
            if faces:
                pass
    # the lash helpers are grouped together with helper-tights in the OBJ, so rebuild them from their vertex ranges
    allf = [[i for i, _ in f] for f in body.B['faces']]
    n = len(P)
    M = {}
    for name, parts in MORPHS.items():
        d = np.zeros((n, 3))
        for t, kk in parts: d += kk * base.target('expression/units/caucasian/' + t, n) * body.B['scale']
        M[name] = d
    bodyV = body.mesh.V
    for s in 'lr':
        ids = set(int(i) for k in (1, 2) for i in idx(f'helper-{s}-eyelashes-{k}'))
        faces = [f for f in allf if all(i in ids for i in f)]
        if not faces: raise RuntimeError('no lash faces')
        used = sorted({i for f in faces for i in f})
        dist = {i: body.tree.query(P[i])[0] for i in used}
        F, UV = [], []
        xs = P[used][:, 0]; x0, x1 = xs.min(), xs.max()
        med = np.median(list(dist.values()))
        for f in faces:
            F.append(f)
            UV.append(np.array([((P[i, 0] - x0) / (x1 - x0), 0.02 if dist[i] <= med else .98) for i in f]))
        m = Mesh(P.copy(), F, UV, None, {k: v.copy() for k, v in M.items()})
        m.W = np.zeros((n, len(SKEL))); m.W[:, BI['head']] = 1
        m = m.compact()
        # shorten: male lashes
        c = body.eye[s]
        root = np.array([min((dist[i], i) for i in used)[0]])
        for f, u in zip(m.F, m.UV):
            for i, (uu, vv) in zip(f, u):
                if vv > .5:
                    roots = [j for j, (a, b) in zip(f, u) if b < .5]
                    if roots:
                        j = min(roots, key=lambda j: np.linalg.norm(m.V[j] - m.V[i]))
                        if not hasattr(m, '_done'): m._done = set()
                        if i not in m._done:
                            m.V[i] = m.V[j] + (m.V[i] - m.V[j]) * .8; m._done.add(i)
        out.append(m)
    return geo.merge(out)

class Head:
    def __init__(s, body, skin):
        s.body = body
        T, _ = skin.tris()
        s.skin = skin; s.T = T
        s.bvh = BVHTree.FromPolygons([mathutils.Vector(v) for v in skin.V], T.tolist())
        e = (body.eye['l'] + body.eye['r']) / 2
        s.eye = e
        s.C = np.array([0, e[1] + .015, e[2] - .095])
    def snap(s, p, lift):
        loc, n, _, _ = s.bvh.find_nearest(mathutils.Vector(p))
        loc, n = np.array(loc), np.array(n)
        if n @ (loc - s.C) < 0: n = -n
        return loc + n * lift, n
    def ray_front(s, x, y):
        hit = s.bvh.ray_cast(mathutils.Vector((x, y, s.eye[2] + .12)), mathutils.Vector((0, 0, -1)))
        return None if hit[0] is None else np.array(hit[0])

    def hairline(s, P):
        """signed height above the hairline (positive = scalp), metres"""
        d = P - s.C
        az = np.degrees(np.abs(np.arctan2(d[:, 0], d[:, 2])))
        rel = np.interp(az, [0, 25, 42, 55, 68, 80, 90, 104, 118, 135, 155, 180],
                            [.070, .072, .070, .044, .014, .022, .027, .002, -.036, -.058, -.068, -.070])
        return P[:, 1] - (s.eye[1] + rel) + (fbm(P, 90, 3, 3) - .5) * .012

    def sample(s, mask_fn, count, rng):
        V, T = s.skin.V, s.T
        a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        cen = (a + b + c) / 3
        area = area * mask_fn(cen)
        ti = rng.choice(len(T), count, p=area / area.sum())
        r1 = np.sqrt(rng.random(count))[:, None]; r2 = rng.random(count)[:, None]
        return a[ti] * (1 - r1) + b[ti] * r1 * (1 - r2) + c[ti] * r1 * r2

    def card(s, root, dirfn, length, width, segs, lift0, lift1, rng, strip):
        pts, ns = [], []
        p, n = s.snap(root, lift0)
        step = length / segs
        jitter = rng.normal(0, .25, 3)
        for k in range(segs + 1):
            pts.append(p); ns.append(n)
            d = dirfn(p) + jitter * (.3 + k / segs)
            d -= n * (d @ n)
            d /= np.linalg.norm(d) + 1e-9
            t = (k + 1) / segs
            q, n = s.snap(p + d * step, lift0 + (lift1 - lift0) * np.sin(t * np.pi * .75))
            p = q
        pts = np.array(pts); ns = np.array(ns)
        rows = []
        for k in range(segs + 1):
            d = pts[min(k + 1, segs)] - pts[max(k - 1, 0)]
            side = np.cross(d, ns[k]); side /= np.linalg.norm(side) + 1e-9
            w = width * (1 - .45 * (k / segs) ** 2) / 2
            rows.append([pts[k] - side * w, pts[k] + side * w + ns[k] * .0006])
        F, UV = [], []
        u0, u1 = strip / 8 + .004, (strip + 1) / 8 - .004
        for k in range(segs):
            F.append([2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2])
            v0, v1 = k / segs * .99 + .005, (k + 1) / segs * .99 + .005
            UV.append(np.array([(u0, v0), (u1, v0), (u1, v1), (u0, v1)]))
        return Mesh(np.array(rows).reshape(-1, 3), F, UV)

    def hair(s):
        rng = np.random.default_rng(11)
        cards = []
        front = s.C[2] + .06
        def top_dir(p):
            d = p - s.C
            az = np.arctan2(d[0], d[2])
            up = d[1] / (np.linalg.norm(d) + 1e-9)
            back = np.array([0, -.25, -1.0])
            if up > .55 and abs(az) < 1.1 or up > .72:   # crown and forelock: swept back and over to the right
                v = back + np.array([-.55 if d[0] < .028 else .5, 0, 0])
            elif abs(az) < 2.3:                # sides: back and down
                v = np.array([0, -.75, -.8])
            else:                              # nape
                v = np.array([0, -1.0, -.1])
            return v / np.linalg.norm(v)
        mask = lambda P: smoothstep(-.001, .006, s.hairline(P))
        roots = s.sample(mask, 2500, rng)
        hl = s.hairline(roots)
        for r, h in zip(roots, hl):
            d = r - s.C
            up = d[1] / np.linalg.norm(d)
            crown = smoothstep(.45, .85, up)
            L = (.028 + .052 * crown) * rng.uniform(.7, 1.3)
            if d[2] < -.05 and up < .3: L = .05 * rng.uniform(.7, 1.3)
            edge = smoothstep(0, .018, h)
            L *= .45 + .55 * edge
            cards.append(s.card(r, top_dir, L, .0068 * rng.uniform(.7, 1.3) * (.55 + .45 * edge), 4,
                                .0008, .0015 + .008 * crown * rng.random() + .003 * rng.random(), rng,
                                int(rng.integers(6))))
        for r in s.sample(mask, 1100, rng):                        # short under-layer hides the scalp
            d = r - s.C
            if d[1] / np.linalg.norm(d) > .7: continue
            cards.append(s.card(r, top_dir, rng.uniform(.012, .022), .006, 2, .0005, .0012, rng, int(rng.integers(6))))
        for r in s.sample(mask, 420, rng):                         # flyaways soften the silhouette
            cards.append(s.card(r, top_dir, rng.uniform(.022, .045), .006, 4, .002, rng.uniform(.006, .016), rng, 6 + int(rng.integers(2))))
        return geo.merge([rigid(c, 'head') for c in cards])

    def beard_mask(s, P):
        m = s.body.mouth; e = s.eye
        x = np.abs(P[:, 0]); y = P[:, 1]
        jawline = np.interp(x, [0, .022, .045, .07], [m[1] + .0, m[1] - .004, m[1] - .002, m[1] + .04])
        low = smoothstep(.004, -.006, y - jawline)
        mou = smoothstep(.026, .02, x) * np.exp(-((y - (m[1] + .0095)) / .0055) ** 2) * (P[:, 2] > m[2] - .03)
        chin = low * smoothstep(s.body.chin[1] - .012, s.body.chin[1] + .002, y) * smoothstep(s.C[2] + .0, s.C[2] + .03, P[:, 2])
        lipzone = np.exp(-((x / .027) ** 4 + ((y - m[1]) / .0085) ** 4))
        return np.clip(chin + mou, 0, 1) * (1 - .97 * lipzone)

    def beard(s):
        rng = np.random.default_rng(23)
        cards = []
        roots = s.sample(s.beard_mask, 900, rng)
        for r in roots:
            L = rng.uniform(.0028, .0048)
            d = np.array([np.sign(r[0]) * .25, -1.0, .35])
            cards.append(s.card(r, lambda p: d, L, .0028, 2, .0002, .0012 * rng.uniform(.5, 1.4), rng, 6 + int(rng.integers(2))))
        m = geo.merge([rigid(c, 'head') for c in cards])
        from scipy.spatial import cKDTree
        _, i = cKDTree(s.skin.V).query(m.V)
        m.M = {'mouth_open': s.skin.M['mouth_open'][i]}
        return m

    def brows(s):
        rng = np.random.default_rng(31)
        cards = []
        for side, key in ((1, 'l'), (-1, 'r')):
            ex, ey, ez = s.body.eye[key]
            for i in range(130):
                t = rng.random()                              # 0 inner .. 1 outer
                x = ex + side * (-.019 + .046 * t)
                y = ey + .0175 + .0065 * np.sin(np.pi * min(t * 1.15, 1) * .8) - .003 * t * t + rng.normal(0, .0019) * (1 - .5 * t)
                p = s.ray_front(x, y)
                if p is None: continue
                if side > 0 and .70 < t < .76: continue        # old scar through the left brow
                d = np.array([side * (.25 + 1.0 * t), .75 - 1.15 * t, 0])
                cards.append(rigid(s.card(p, lambda q: d / np.linalg.norm(d), rng.uniform(.006, .01), .0022, 2,
                                          .0004, .0012, rng, 6 + int(rng.integers(2))), 'head'))
        m = geo.merge(cards)
        # brows follow the face morph
        sk = s.skin; from scipy.spatial import cKDTree
        _, i = cKDTree(sk.V).query(m.V)
        m.M = {k: sk.M[k][i] for k in ('brow_down', 'squint')}
        return m

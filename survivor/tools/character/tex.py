"""UV island packing, ambient occlusion and a UV-space baker: every texel knows its 3D position and tangent frame."""
import numpy as np, bpy, mathutils
from mathutils.bvhtree import BVHTree
from scipy.spatial import cKDTree
from scipy import ndimage

def islands(m):
    parent = list(range(len(m.F)))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    seen = {}
    for fi, f in enumerate(m.F):
        n = len(f)
        for i in range(n):
            a, b = f[i], f[(i + 1) % n]
            ua, ub = m.UV[fi][i], m.UV[fi][(i + 1) % n]
            if a > b: a, b, ua, ub = b, a, ub, ua
            k = (a, b, round(float(ua[0]), 4), round(float(ua[1]), 4), round(float(ub[0]), 4), round(float(ub[1]), 4))
            if k in seen: parent[find(fi)] = find(seen[k])
            else: seen[k] = fi
    out = {}
    for fi in range(len(m.F)): out.setdefault(find(fi), []).append(fi)
    return list(out.values())

def area2(p):
    x, y = p[:, 0], p[:, 1]
    return .5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))

def pack(meshes, size, boost=None, pad=5):
    """give all meshes of one atlas non-overlapping UVs with even texel density"""
    boxes = []
    for mi, m in enumerate(meshes):
        for faces in islands(m):
            a3 = au = 0
            for fi in faces:
                p = m.V[m.F[fi]]
                a3 += .5 * np.linalg.norm(sum(np.cross(p[i], p[(i + 1) % len(p)]) for i in range(len(p))))
                au += area2(m.UV[fi])
            pts = np.vstack([m.UV[fi] for fi in faces])
            lo, hi = pts.min(0), pts.max(0)
            k = np.sqrt(a3 / max(au, 1e-12)) * (boost[mi] if boost else 1)
            wh = np.maximum((hi - lo) * k, 1e-4)
            rot = wh[0] < wh[1]                        # lay every island flat
            boxes.append(dict(m=m, faces=faces, lo=lo, k=k, wh=wh[::-1] if rot else wh, rot=rot))
    boxes.sort(key=lambda b: -b['wh'][1])
    def place(s):
        x = y = row = 0
        pos = []
        for b in boxes:
            w, h = b['wh'] * s + pad
            if w > size: return None
            if x + w > size: x, y, row = 0, y + row, 0
            pos.append((x, y)); x += w; row = max(row, h)
        return pos if y + row <= size else None
    lo, hi = 1.0, 40000.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if place(mid): lo = mid
        else: hi = mid
    for b, (x, y) in zip(boxes, place(lo)):
        m = b['m']
        for fi in b['faces']:
            u = (m.UV[fi] - b['lo']) * b['k']
            if b['rot']:
                width = b['wh'][1]
                u = np.c_[u[:, 1], width - u[:, 0]]
            m.UV[fi] = (u * lo + [x + pad / 2, y + pad / 2]) / size
    return 1.0 / lo           # metres per texel

def pack_scaled(meshes, size, pad=6):
    """shelf-pack islands keeping their current relative UV scale"""
    boxes = []
    for m in meshes:
        pts = np.vstack(m.UV); lo, hi = pts.min(0), pts.max(0)
        boxes.append((m, lo, np.maximum(hi - lo, 1e-5)))
    boxes.sort(key=lambda b: -b[2][1])
    def place(s):
        x = y = row = 0; pos = []
        for m, lo, wh in boxes:
            w, h = wh * s + pad
            if w > size: return None
            if x + w > size: x, y, row = 0, y + row, 0
            pos.append((x, y)); x += w; row = max(row, h)
        return pos if y + row <= size else None
    a, b = 1.0, 1e6
    for _ in range(50):
        mid = (a + b) / 2
        if place(mid): a = mid
        else: b = mid
    for (m, lo, wh), (x, y) in zip(boxes, place(a)):
        m.UV = [((u - lo) * a + [x + pad / 2, y + pad / 2]) / size for u in m.UV]

def vertex_ao(meshes, rays=28, dist=.16):
    V, T, o = [], [], 0
    for m in meshes:
        t, _ = m.tris(); V.append(m.V); T.append(t + o); o += len(m.V)
    V, T = np.vstack(V), np.vstack(T)
    bvh = BVHTree.FromPolygons([mathutils.Vector(v) for v in V], T.tolist())
    rng = np.random.default_rng(5)
    u1, u2 = (np.arange(rays) + .5) / rays, rng.random(rays)
    d = np.c_[np.sqrt(u1) * np.cos(2 * np.pi * u2), np.sqrt(u1) * np.sin(2 * np.pi * u2), np.sqrt(1 - u1)]
    out = []
    for m in meshes:
        N = m.normals()
        ao = np.ones(len(m.V))
        for i, (p, n) in enumerate(zip(m.V, N)):
            a = np.array([1.0, 0, 0]) if abs(n[0]) < .9 else np.array([0, 1.0, 0])
            t = np.cross(n, a); t /= np.linalg.norm(t); b = np.cross(n, t)
            dirs = d @ np.array([t, b, n])
            origin = mathutils.Vector(p + n * .0025)
            occ = 0
            for r in dirs:
                hit = bvh.ray_cast(origin, mathutils.Vector(r), dist)
                if hit[0] is not None: occ += 1 - .6 * hit[3] / dist
            ao[i] = 1 - occ / rays
        out.append(ao)
    return out

class Bake:
    def __init__(s, size, parts, attrs=()):
        """parts: [(mesh, part_id, vertex_ao)]"""
        W = H = size
        cov = np.zeros((H, W), bool)
        P = np.zeros((H, W, 3), np.float32); N = P.copy(); T = P.copy(); B = P.copy()
        pid = np.zeros((H, W), np.int16); ao = np.ones((H, W), np.float32); edge = np.ones((H, W), np.float32)
        A = {k: np.zeros((H, W), np.float32) for k in attrs}
        for m, part, vao in parts:
            tri, uv = m.tris()
            nrm = m.normals()
            bv = sorted({a for a, _, _ in m.boundary()})
            vedge = cKDTree(m.V[bv]).query(m.V)[0] if bv else np.full(len(m.V), .5)
            px = uv * size; px[:, :, 1] = size - px[:, :, 1]        # image rows run down
            for ti in range(len(tri) - 1, -1, -1):
                q = px[ti]; idx = tri[ti]
                x0, y0 = np.floor(q.min(0) - 1).astype(int); x1, y1 = np.ceil(q.max(0) + 1).astype(int)
                x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
                d = (q[1, 1] - q[2, 1]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 1] - q[2, 1])
                if abs(d) < 1e-9 or x1 <= x0 or y1 <= y0: continue
                gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
                l0 = ((q[1, 1] - q[2, 1]) * (gx - q[2, 0]) + (q[2, 0] - q[1, 0]) * (gy - q[2, 1])) / d
                l1 = ((q[2, 1] - q[0, 1]) * (gx - q[2, 0]) + (q[0, 0] - q[2, 0]) * (gy - q[2, 1])) / d
                l2 = 1 - l0 - l1
                inside = (l0 >= -.02) & (l1 >= -.02) & (l2 >= -.02)
                if not inside.any(): continue
                yy, xx = np.nonzero(inside); Y, X = yy + y0, xx + x0
                L = np.c_[l0[inside], l1[inside], l2[inside]].astype(np.float32)
                p3 = m.V[idx]
                P[Y, X] = L @ p3; N[Y, X] = L @ nrm[idx]
                e1, e2 = p3[1] - p3[0], p3[2] - p3[0]
                du1, du2 = uv[ti, 1] - uv[ti, 0], uv[ti, 2] - uv[ti, 0]
                det = du1[0] * du2[1] - du2[0] * du1[1]
                if abs(det) > 1e-14:
                    t = (e1 * du2[1] - e2 * du1[1]) / det; b = (e2 * du1[0] - e1 * du2[0]) / det
                    T[Y, X] = t / (np.linalg.norm(t) + 1e-12); B[Y, X] = b / (np.linalg.norm(b) + 1e-12)
                cov[Y, X] = True; pid[Y, X] = part
                ao[Y, X] = L @ vao[idx]; edge[Y, X] = L @ vedge[idx]
                for k in attrs:
                    if k in m.M: A[k][Y, X] = L @ m.M[k][idx, 0]
        s.cov = cov; s.size = size
        _, (iy, ix) = ndimage.distance_transform_edt(~cov, return_indices=True)
        s.fill = (iy, ix)
        f = lambda a: a[cov]
        s.P, s.T, s.B = f(P), f(T), f(B)
        n = f(N); s.N = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-9)
        s.pid, s.ao, s.edge = f(pid), f(ao), f(edge)
        s.A = {k: f(v) for k, v in A.items()}
        # texel footprint in metres
        a = 0
        s.texel = float(np.median(np.linalg.norm(np.diff(P, axis=1), axis=2)[cov[:, 1:] & cov[:, :-1]]))

    def image(s, values):
        """scatter per-texel values back into a padded uint8 image"""
        values = np.asarray(values)
        shape = (s.size, s.size) + values.shape[1:]
        a = np.zeros(shape, np.float32); a[s.cov] = values
        a = a[s.fill[0], s.fill[1]]
        return (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)

    def normal_map(s, height_fn, strength=1.0):
        e = max(s.texel, .00035)
        h0 = height_fn(s.P)
        hx = height_fn(s.P + s.T * e); hy = height_fn(s.P + s.B * e)
        n = np.c_[-(hx - h0) / e * strength, -(hy - h0) / e * strength, np.ones(len(h0))]
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        return s.image(n * .5 + .5)

class View:
    """the texels of one part"""
    def __init__(s, bake, sel):
        s.P, s.N, s.ao, s.edge = bake.P[sel], bake.N[sel], bake.ao[sel], bake.edge[sel]
        s.A = {k: v[sel] for k, v in bake.A.items()}

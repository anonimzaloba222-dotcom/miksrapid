"""Tiny numpy mesh toolkit: polygon mesh with UVs, weights, morphs; subdivision, clipping, lofts, noise."""
import numpy as np, scipy.sparse as sp

class Mesh:
    def __init__(s, V, F, UV=None, W=None, M=None):
        s.V = np.asarray(V, float)
        s.F = [list(map(int, f)) for f in F]
        s.UV = [np.asarray(u, float) for u in UV] if UV is not None else [np.zeros((len(f), 2)) for f in s.F]
        s.W = W
        s.M = M if M is not None else {}
    def copy(s):
        return Mesh(s.V.copy(), [f[:] for f in s.F], [u.copy() for u in s.UV],
                    None if s.W is None else s.W.copy(), {k: v.copy() for k, v in s.M.items()})
    def tris(s):
        T, U = [], []
        for f, u in zip(s.F, s.UV):
            for i in range(1, len(f) - 1):
                T.append((f[0], f[i], f[i + 1])); U.append((u[0], u[i], u[i + 1]))
        return np.array(T, int).reshape(-1, 3), np.array(U, float).reshape(-1, 3, 2)
    def normals(s):
        T, _ = s.tris()
        fn = np.cross(s.V[T[:, 1]] - s.V[T[:, 0]], s.V[T[:, 2]] - s.V[T[:, 0]])
        N = np.zeros_like(s.V)
        for k in range(3): np.add.at(N, T[:, k], fn)
        return N / (np.linalg.norm(N, axis=1, keepdims=True) + 1e-20)
    def compact(s):
        used = np.unique(np.concatenate([np.array(f) for f in s.F]))
        re = -np.ones(len(s.V), int); re[used] = np.arange(len(used))
        s.V = s.V[used]; s.F = [[int(re[i]) for i in f] for f in s.F]
        if s.W is not None: s.W = s.W[used]
        s.M = {k: v[used] for k, v in s.M.items()}
        return s
    def select(s, keep):
        m = Mesh(s.V.copy(), [f for f, k in zip(s.F, keep) if k], [u.copy() for u, k in zip(s.UV, keep) if k],
                 None if s.W is None else s.W.copy(), {k: v.copy() for k, v in s.M.items()})
        return m.compact()
    def centroids(s):
        return np.array([s.V[f].mean(0) for f in s.F])
    def edges(s):
        E = {}
        for fi, f in enumerate(s.F):
            for i in range(len(f)):
                a, b = f[i], f[(i + 1) % len(f)]
                E.setdefault((min(a, b), max(a, b)), []).append((fi, a, b))
        return E
    def boundary(s):
        return [(v[0][1], v[0][2], v[0][0]) for v in s.edges().values() if len(v) == 1]

    def subdivide(s):
        """one Catmull-Clark level applied identically to positions, weights and morphs"""
        n, E = len(s.V), s.edges()
        ek = list(E.keys()); eid = {k: i for i, k in enumerate(ek)}
        nf, ne = len(s.F), len(ek)
        r, c, d = [], [], []
        for fi, f in enumerate(s.F):
            for v in f: r.append(fi); c.append(v); d.append(1 / len(f))
        Fm = sp.csr_matrix((d, (r, c)), (nf, n))
        boundary_e = np.array([len(E[k]) != 2 for k in ek])
        er, ec, ed, fr, fc, fd = [], [], [], [], [], []
        for i, k in enumerate(ek):
            if boundary_e[i]:
                er += [i, i]; ec += list(k); ed += [.5, .5]
            else:
                er += [i, i]; ec += list(k); ed += [.25, .25]
                fr += [i, i]; fc += [E[k][0][0], E[k][1][0]]; fd += [.25, .25]
        Em = sp.csr_matrix((ed, (er, ec)), (ne, n)) + sp.csr_matrix((fd, (fr, fc)), (ne, nf)) @ Fm
        val = np.zeros(n); nbf = [[] for _ in range(n)]; nbe = [[] for _ in range(n)]; bnd = [[] for _ in range(n)]
        for i, (a, b) in enumerate(ek):
            nbe[a].append(b); nbe[b].append(a)
            if boundary_e[i]: bnd[a].append(b); bnd[b].append(a)
        for fi, f in enumerate(s.F):
            for v in f: nbf[v].append(fi)
        vr, vc, vd, gr, gc, gd = [], [], [], [], [], []
        for v in range(n):
            if bnd[v]:
                if len(bnd[v]) == 2:
                    vr += [v] * 3; vc += [v, *bnd[v]]; vd += [.75, .125, .125]
                else: vr.append(v); vc.append(v); vd.append(1)
                continue
            k = len(nbe[v])
            if k < 3: vr.append(v); vc.append(v); vd.append(1); continue
            vr.append(v); vc.append(v); vd.append((k - 2) / k)          # (F + 2R + (k-3)P)/k
            for o in nbe[v]: vr.append(v); vc.append(o); vd.append(1 / k / k)
            for fi in nbf[v]: gr.append(v); gc.append(fi); gd.append(1 / k / len(nbf[v]))
        Vm = sp.csr_matrix((vd, (vr, vc)), (n, n)) + sp.csr_matrix((gd, (gr, gc)), (n, nf)) @ Fm
        S = sp.vstack([Vm, Em, Fm]).tocsr()
        F, UV = [], []
        for fi, f in enumerate(s.F):
            m = len(f); u = s.UV[fi]; cu = u.mean(0)
            for i in range(m):
                a, b, p = f[i], f[(i + 1) % m], f[i - 1]
                F.append([a, n + eid[(min(a, b), max(a, b))], n + ne + fi, n + eid[(min(a, p), max(a, p))]])
                UV.append(np.array([u[i], (u[i] + u[(i + 1) % m]) / 2, cu, (u[i] + u[i - 1]) / 2]))
        out = Mesh(S @ s.V, F, UV, None if s.W is None else S @ s.W, {k: S @ v for k, v in s.M.items()})
        return out.compact()

    def clip(s, field):
        """keep the part where per-vertex field <= 0, cutting faces exactly on the zero line"""
        f = np.asarray(field, float)
        V = list(s.V); W = None if s.W is None else list(s.W); M = {k: list(v) for k, v in s.M.items()}
        cache = {}
        def cut(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                i, j = k; t = f[i] / (f[i] - f[j])
                cache[k] = (len(V), i, t)
                V.append(s.V[i] * (1 - t) + s.V[j] * t)
                if W is not None: W.append(s.W[i] * (1 - t) + s.W[j] * t)
                for kk in M: M[kk].append(s.M[kk][i] * (1 - t) + s.M[kk][j] * t)
            return cache[k]
        F, UV = [], []
        for face, uv in zip(s.F, s.UV):
            poly, pu = [], []
            m = len(face)
            for i in range(m):
                a, b = face[i], face[(i + 1) % m]
                if f[a] <= 0: poly.append(a); pu.append(uv[i])
                if (f[a] <= 0) != (f[b] <= 0):
                    idx, start, t = cut(a, b)
                    tt = t if start == a else 1 - t
                    poly.append(idx); pu.append(uv[i] * (1 - tt) + uv[(i + 1) % m] * tt)
            if len(poly) < 3: continue
            if len(poly) <= 4: F.append(poly); UV.append(np.array(pu))
            else:
                for i in range(1, len(poly) - 1): F.append([poly[0], poly[i], poly[i + 1]]); UV.append(np.array([pu[0], pu[i], pu[i + 1]]))
        out = Mesh(V, F, UV, None if W is None else np.array(W), {k: np.array(v) for k, v in M.items()})
        return out.compact()

    def smooth(s, iters, lam=.5, pin_boundary=True):
        E = np.array(list(s.edges().keys()))
        n = len(s.V)
        A = sp.csr_matrix((np.ones(len(E) * 2), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), (n, n))
        deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
        L = sp.diags(1 / deg) @ A
        free = np.ones(n, bool)
        bnd = s.boundary()
        bv = np.zeros(n, bool)
        for a, b, _ in bnd: bv[a] = bv[b] = True
        B = sp.lil_matrix((n, n))
        for a, b, _ in bnd: B[a, b] = 1; B[b, a] = 1
        B = B.tocsr(); bdeg = np.maximum(np.asarray(B.sum(1)).ravel(), 1); B = sp.diags(1 / bdeg) @ B
        for _ in range(iters):
            T = L @ s.V
            if pin_boundary: T[bv] = (B @ s.V)[bv]      # boundary smooths only along itself
            s.V += lam * (T - s.V)
        return s

    def rim(s, depth, inset=0.0):
        """turn every open edge inward so the garment has visible thickness"""
        N = s.normals()
        bnd = s.boundary()
        new = {}
        V, W, M = list(s.V), None if s.W is None else list(s.W), {k: list(v) for k, v in s.M.items()}
        # inward in-surface direction at boundary vertices
        inward = np.zeros_like(s.V)
        for a, b, fi in bnd:
            c = s.V[s.F[fi]].mean(0); d = c - (s.V[a] + s.V[b]) / 2
            d /= np.linalg.norm(d) + 1e-9
            inward[a] += d; inward[b] += d
        inward /= np.linalg.norm(inward, axis=1, keepdims=True) + 1e-9
        def nv(i):
            if i not in new:
                new[i] = len(V); V.append(s.V[i] - N[i] * depth + inward[i] * inset)
                if W is not None: W.append(s.W[i])
                for k in M: M[k].append(s.M[k][i])
            return new[i]
        F, UV = list(s.F), list(s.UV)
        for a, b, fi in bnd:
            f, u = s.F[fi], s.UV[fi]
            ua, ub = u[f.index(a)], u[f.index(b)]
            uc = u.mean(0)
            ia, ib = ua + (uc - ua) * .35, ub + (uc - ub) * .35
            F.append([b, a, nv(a), nv(b)]); UV.append(np.array([ub, ua, ia, ib]))
        s.V = np.array(V); s.F = F; s.UV = UV
        if W is not None: s.W = np.array(W)
        s.M = {k: np.array(v) for k, v in M.items()}
        return s

def merge(meshes):
    V, F, UV, W = [], [], [], []
    keys = set().union(*[m.M.keys() for m in meshes])
    M = {k: [] for k in keys}
    o = 0
    for m in meshes:
        V.append(m.V); W.append(m.W); F += [[i + o for i in f] for f in m.F]; UV += m.UV
        for k in keys: M[k].append(m.M.get(k, np.zeros_like(m.V)))
        o += len(m.V)
    return Mesh(np.vstack(V), F, UV, None if W[0] is None else np.vstack(W), {k: np.vstack(v) for k, v in M.items()})

def grid(P, closed_u=False, flip=False, uv_scale=None):
    """mesh from a (nv, nu, 3) lattice; UVs proportional to arc length"""
    P = np.asarray(P, float); nv, nu = P.shape[:2]
    du = np.linalg.norm(np.diff(np.concatenate([P, P[:, :1]], 1) if closed_u else P, axis=1), axis=2).mean(0)
    u = np.r_[0, np.cumsum(du)]
    v = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=2).mean(1))]
    F, UV = [], []
    for j in range(nv - 1):
        for i in range(nu if closed_u else nu - 1):
            i2 = (i + 1) % nu
            f = [j * nu + i, j * nu + i2, (j + 1) * nu + i2, (j + 1) * nu + i]
            q = [(u[i], v[j]), (u[i + 1], v[j]), (u[i + 1], v[j + 1]), (u[i], v[j + 1])]
            if flip: f, q = f[::-1], q[::-1]
            F.append(f); UV.append(np.array(q))
    return Mesh(P.reshape(-1, 3), F, UV)

# ---------------------------------------------------------------- noise (vectorised value noise)
_R = np.random.default_rng(1234).random((64, 64, 64)).astype(np.float32)
def vnoise(p, freq, seed=0):
    q = p * freq + seed * 17.31
    i = np.floor(q).astype(np.int64); f = (q - i).astype(np.float32)
    f = f * f * (3 - 2 * f)
    i0 = i & 63; i1 = (i + 1) & 63
    x0, y0, z0 = i0[..., 0], i0[..., 1], i0[..., 2]; x1, y1, z1 = i1[..., 0], i1[..., 1], i1[..., 2]
    fx, fy, fz = f[..., 0], f[..., 1], f[..., 2]
    a = _R[x0, y0, z0] * (1 - fx) + _R[x1, y0, z0] * fx
    b = _R[x0, y1, z0] * (1 - fx) + _R[x1, y1, z0] * fx
    c = _R[x0, y0, z1] * (1 - fx) + _R[x1, y0, z1] * fx
    d = _R[x0, y1, z1] * (1 - fx) + _R[x1, y1, z1] * fx
    return (a * (1 - fy) + b * fy) * (1 - fz) + (c * (1 - fy) + d * fy) * fz
def fbm(p, freq, oct=4, seed=0):
    s, a, t = 0, 1, 0
    for o in range(oct):
        s = s + a * vnoise(p, freq * 2 ** o, seed + o * 5); t += a; a *= .55
    return s / t
def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)

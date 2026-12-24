"""Small quad-mesh toolkit: subdivision with corner attributes, smoothing operators, grid lines."""
import numpy as np, scipy.sparse as sp

def edges_of(F):
    E = np.stack([F, np.roll(F, -1, 1)], -1).reshape(-1, 2); E = np.sort(E, 1); return np.unique(E, axis=0, return_inverse=True)

def subdivide(V, F, corner=None, face=None, smooth=False, vattr=None):
    """V (n,d) F (m,4). Old vertices keep their index; then edge points; then face points. corner: dict of (m,4,k)."""
    E, inv = edges_of(F); inv = inv.reshape(-1); n, ne, m = len(V), len(E), len(F); fe = inv.reshape(m, 4)
    fp = V[F].mean(1); ep = V[E].mean(1)
    if smooth:   # Catmull-Clark positions
        cnt = np.zeros(ne); np.add.at(cnt, fe.ravel(), 1); fsum = np.zeros((ne, V.shape[1])); np.add.at(fsum, fe.ravel(), np.repeat(fp, 4, 0))
        inner = cnt == 2; mid = V[E].mean(1); ep = mid.copy(); ep[inner] = (V[E[inner]].sum(1) + fsum[inner]) / 4
        val = np.zeros(n); np.add.at(val, E.ravel(), 1); R = np.zeros_like(V); np.add.at(R, E[:, 0], mid); np.add.at(R, E[:, 1], mid)
        nf = np.zeros(n); Q = np.zeros_like(V); np.add.at(nf, F.ravel(), 1); np.add.at(Q, F.ravel(), np.repeat(fp, 4, 0))
        bnd = np.zeros(n, bool); bnd[E[~inner].ravel()] = True; k = val[:, None]
        Vn = np.where(bnd[:, None], V, (Q / nf[:, None] + 2 * R / k + (k - 3) * V) / k)
        be = E[~inner]; s = np.zeros_like(V); c = np.zeros(n); np.add.at(s, be[:, 0], V[be[:, 1]]); np.add.at(s, be[:, 1], V[be[:, 0]]); np.add.at(c, be.ravel(), 1)
        reg = bnd & (c == 2); Vn[reg] = .75 * V[reg] + .125 * s[reg]
    else: Vn = V
    V2 = np.vstack([Vn, ep, fp]); e = n + fe; c = (n + ne + np.arange(m))[:, None]
    F2 = np.stack([np.stack([F[:, k], e[:, k], c[:, 0], e[:, (k + 3) % 4]], 1) for k in range(4)], 1).reshape(-1, 4)
    out = [V2, F2]
    if corner is not None:
        o = {}
        for name, C in corner.items():
            C = np.asarray(C, float); mid = (C + np.roll(C, -1, 1)) / 2; ctr = C.mean(1)
            o[name] = np.stack([np.stack([C[:, k], mid[:, k], ctr, mid[:, (k + 3) % 4]], 1) for k in range(4)], 1).reshape(-1, 4, C.shape[2])
        out.append(o)
    if face is not None: out.append({k: np.repeat(a, 4, 0) for k, a in face.items()})
    if vattr is not None: out.append({k: np.concatenate([a, a[E].mean(1), a[F].mean(1)]) for k, a in vattr.items()})
    return out

def adjacency(n, F):
    E, _ = edges_of(F); A = sp.coo_matrix((np.ones(len(E)), (E[:, 0], E[:, 1])), (n, n)); return (A + A.T).tocsr()
def laplace_op(n, F, bnd_free=False):
    """row-normalised neighbour average; boundary vertices average only along the boundary"""
    E, inv = edges_of(F); inv = inv.reshape(-1); cnt = np.bincount(inv, minlength=len(E)); be = E[cnt == 1]; b = np.zeros(n, bool); b[be.ravel()] = True
    A = sp.coo_matrix((np.ones(len(E)), (E[:, 0], E[:, 1])), (n, n)); A = (A + A.T).tolil(); A = A.tocsr()
    B = sp.coo_matrix((np.ones(len(be)), (be[:, 0], be[:, 1])), (n, n)); B = (B + B.T).tocsr()
    D = sp.diags((~b).astype(float)) @ A + sp.diags(b.astype(float)) @ B; s = np.asarray(D.sum(1)).ravel(); s[s == 0] = 1
    return sp.diags(1 / s) @ D, b

def quad_normals(V, F):
    n = np.cross(V[F[:, 2]] - V[F[:, 0]], V[F[:, 3]] - V[F[:, 1]]); o = np.zeros_like(V)
    for k in range(4): np.add.at(o, F[:, k], n)
    return o / (np.linalg.norm(o, axis=1, keepdims=True) + 1e-15)

def grid_triples(F, n):
    """(i,j,k) runs of consecutive vertices along quad grid lines (straight through regular vertices)."""
    E, inv = edges_of(F); fe = inv.reshape(len(F), 4); out = []
    # around a vertex, edges e_a and e_b are 'opposite' if they share no face
    ef = [[] for _ in range(len(E))]
    for fi, r in enumerate(fe):
        for q in r: ef[q].append(fi)
    ve = [[] for _ in range(n)]
    for ei, (a, b) in enumerate(E): ve[a].append(ei); ve[b].append(ei)
    for v, L in enumerate(ve):
        k = len(L)
        for x in range(k):
            for y in range(x + 1, k):
                if set(ef[L[x]]) & set(ef[L[y]]): continue
                if k == 4 or k == 3 or k > 4:
                    a = E[L[x]].sum() - v; b = E[L[y]].sum() - v; out.append((a, v, b))
    return np.array(out, np.int64)

def orient(F, seed=0):
    """make winding consistent over the whole (connected) mesh; returns flip mask"""
    from collections import deque
    E, inv = edges_of(F); fe = inv.reshape(len(F), 4); ef = {}
    dirn = np.where(F < np.roll(F, -1, 1), 1, -1)
    for fi in range(len(F)):
        for k in range(4): ef.setdefault(fe[fi, k], []).append((fi, dirn[fi, k]))
    s = np.zeros(len(F), int); s[seed] = 1; q = deque([seed])
    while q:
        a = q.popleft()
        for k in range(4):
            L = ef[fe[a, k]]
            if len(L) != 2: continue
            (f0, d0), (f1, d1) = L; b, da, db = (f1, d0, d1) if f0 == a else (f0, d1, d0)
            if s[b] == 0: s[b] = -s[a] * da * db; q.append(b)
    return s < 0

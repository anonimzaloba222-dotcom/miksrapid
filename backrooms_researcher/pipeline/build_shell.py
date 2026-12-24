"""Fit the smooth garment shell (levels 1..2) around the body: this is the un-wrinkled pattern shape."""
import numpy as np, sys, time
from garment import *; from fields import *
from scipy.sparse.csgraph import dijkstra

def outward(V, F):
    fl = orient(F); F2 = F.copy(); F2[fl] = F[fl][:, ::-1]
    c = V[F2].mean(1); n = np.cross(V[F2[:, 2]] - V[F2[:, 0]], V[F2[:, 3]] - V[F2[:, 1]]); s = (n[:200, :2] * c[:200, :2]).sum(1).mean()
    if s < 0: F2 = F2[:, ::-1]; fl = ~fl
    return F2, fl

def ease_torso(X):
    z = X[:, 2]; return .027 + .012 * np.exp(-((z - 1.00) / .11)**2) + .006 * np.exp(-((z - .84) / .06)**2)
def ease_arm(T, L): return .025 + .006 * np.exp(-((T - .27) / .06)**2) - .010 * ss(L - .10, L, T)
def ease_leg(T, L): return .026 + .010 * np.exp(-((T - .43) / .08)**2) + .006 * np.exp(-((T - .10) / .08)**2) - .010 * ss(L - .24, L - .12, T)

def target_field(X, vp, St, arm, leg, Sf, dj):
    """signed distance to the desired garment surface + gradient. Parts stay on their own side of the
    bisector between neighbouring body volumes, so sleeve/torso and leg/leg never web together."""
    d, G = sd.sample(St, sd.LO, sd.H, X); gt = G / (np.linalg.norm(G, axis=1, keepdims=True) + 1e-9); g = gt.copy(); GAP = .004
    D, GF = sd.sample(Sf, sd.LO, sd.H, X); GF = GF / (np.linalg.norm(GF, axis=1, keepdims=True) + 1e-9); w = ss(.03, .15, dj)   # full body field close to seams
    mix = lambda a, ga: (D * (1 - w) + a * w, GF * (1 - w)[:, None] + ga * w[:, None])
    dt, gt2 = mix(d, gt); f = dt - ease_torso(X); g = gt2.copy()
    def bis(fo, own, other, go, gother):
        h = (own - other + GAP) * .5; u = go - gother; u = u / (np.linalg.norm(u, axis=1, keepdims=True) + 1e-9); m = h > fo
        return np.where(m, h, fo), np.where(m[:, None], u, go)
    for sx, pa, pl in ((1, 3, 1), (-1, 4, 2)):
        S = np.array([sx, 1, 1]); q = X * S; near = q[:, 0] > .08
        a, ga, Ta = arm.phi(q); ga = ga * S; m = vp == pa; am, gm = mix(a, ga); fo = am - ease_arm(Ta, arm.L[-1]); fa, gg = bis(fo, a, d, gm, gt); lowz = X[:, 2] < 1.365; fa = np.where(lowz, fa, fo); gg = np.where(lowz[:, None], gg, gm); f = np.where(m, fa, f); g = np.where(m[:, None], gg, g)
        m = (vp == 0) & near & (X[:, 2] < 1.36); ft, gg = bis(dt - ease_torso(X), d, a, gt2, ga); f = np.where(m, ft, f); g = np.where(m[:, None], gg, g)
        l, gl, Tl = leg.phi(q); m = vp == pl; gl = gl * S; lm, gl = mix(l, gl); fl = lm - ease_leg(Tl, leg.L[-1]); h = GAP - q[:, 0]; k = h > fl
        f = np.where(m, np.where(k, h, fl), f); g = np.where(m[:, None], np.where(k[:, None], np.array([-sx, 0, 0.]), gl), g)
    return f, g

def seam_curves(V, F, fp, par):
    """fixed positions of the armhole seams and crotch seam at any subdivision level"""
    ids, pos = [], []; isT = np.zeros(len(V), bool); isT[F[fp == 0].ravel()] = True
    for p, sx in ((3, 1), (4, -1)):
        m = fp == p; fi, k = np.where((par[m][:, :, 1] == 0)); vi = F[m][fi, k]; t = par[m][fi, k, 0]; u, j = np.unique(vi, return_index=True); ps = t[j] * np.pi / 8
        x = .199 - .006 * np.cos(ps); y = .008 - .083 * np.sin(ps); z = 1.424 - .101 * np.cos(ps); ids.append(u); pos.append(np.stack([sx * x, y, z], 1))
    m = (fp == 1); fi, k = np.where((par[m][:, :, 1] == 0) & (par[m][:, :, 0] >= 16)); vi = F[m][fi, k]; t = (par[m][fi, k, 0] - 16) / 4; u, j = np.unique(vi, return_index=True); t = t[j]
    ids.append(u); pos.append(np.stack([0 * t, .104 - .222 * t, .845 + .020 * t - .078 * np.sin(np.pi * t)], 1)); return np.concatenate(ids), np.vstack(pos)

def vertex_part(F, fp, n):
    vp = np.zeros(n, int); vp[F[fp == 0].ravel()] = 0
    for p in (1, 2, 3, 4): vp[F[fp == p].ravel()] = p
    t = np.zeros(n, bool); t[F[fp == 0].ravel()] = True; vp[t] = 0; return vp
def junction_distance(V, F, fp, vp):
    E, _ = edges_of(F); w = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1) + 1e-6; A = sp.coo_matrix((w, (E[:, 0], E[:, 1])), (len(V),) * 2).tocsr()
    pf = np.zeros((len(V), 5), bool)
    for p in range(5): pf[F[fp == p].ravel(), p] = True
    j = np.where(pf.sum(1) > 1)[0]; return dijkstra(A, directed=False, indices=j, min_only=True)

def anchor_rings(V, vid, J):
    neck, hem, cuff = rings(vid); V = V.copy()
    for c, i in enumerate(neck):
        th = 2 * np.pi * c / N; x, y = np.cos(th), -np.sin(th); V[i] = [.097 * x, -.006 + .096 * y, 1.558 + (.010 * y if y > 0 else .050 * y)]
    for s, sx in (('l', 1), ('r', -1)):
        S = np.diag([sx, 1, 1]); el, wr = J['lowerarm_l'][:3, 3], J['hand_l'][:3, 3]; d = norm(wr - el); c = wr - d * .022; top = norm(np.array([1, 0, .45]) - d * (np.array([1, 0, .45]) @ d)); fr = np.cross(top, d); fr = fr if fr[1] < 0 else -fr
        for i, k in enumerate(cuff[s]): ps = i * np.pi / 8; V[k] = S @ (c + .046 * (-np.cos(ps) * top + np.sin(ps) * fr))
        a = J['foot_l'][:3, 3]; k_ = J['calf_l'][:3, 3]; c = a + (k_ - a) * ((.275 - a[2]) / (k_[2] - a[2])) + [0, .004, 0]
        for i, k in enumerate(hem[s]): an = np.pi + (i - 18) * np.pi / 10; V[k] = S @ np.array([c[0] + .067 * np.cos(an), c[1] + .070 * np.sin(an), c[2]])
    return V, np.concatenate([neck, hem['l'], hem['r'], cuff['l'], cuff['r']])

if __name__ == '__main__':
    t0 = time.time(); J, _, _ = load(); arm, leg = make_limbs(); St = torso_sdf(arm); np.save(f'{WORK}/sdf_torso.npy', St); print('fields', round(time.time() - t0, 1), 's')
    from scipy.ndimage import gaussian_filter
    Sf = gaussian_filter(np.load(f'{WORK}/sdf_body.npy'), 1.6).astype(np.float32); V, F, part, par, vid = build_topology(); F2, fl = outward(V, F); par = np.where(fl[:, None, None], par[:, ::-1], par); F = F2
    V, fixv = anchor_rings(V, vid, J); corner = dict(par=par); face = dict(part=part)
    from scipy.spatial import cKDTree
    B = V.copy()                                          # symmetric base layout, used only to find mirror partners
    def relax(V, F, fp, par, b, it, B):
        vp = vertex_part(F, fp, len(V)); L, _ = laplace_op(len(V), F); X = V.copy(); sid, sp_ = seam_curves(V, F, fp, par); X[sid] = sp_
        mi = cKDTree(B).query(B * [-1, 1, 1])[1]; assert (np.sort(mi) == np.arange(len(B))).all()
        for k in range(it):
            if k % 40 == 0: dj = junction_distance(X, F, fp, vp)
            Y = X + .5 * (L @ X - X); f, g = target_field(Y, vp, St, arm, leg, Sf, dj); Y -= (np.clip(f, -.015, .015) * .5)[:, None] * g; Y[b] = V[b]; Y[sid] = sp_
            X = (Y + Y[mi] * [-1, 1, 1]) / 2
        return X, vp, junction_distance(X, F, fp, vp), mi
    V, vp, dj, mi = relax(V, F, face['part'], corner['par'], fixv, 60, B)
    for lvl in (1, 2):
        B = subdivide(B, F)[0]; V, F, corner, face = subdivide(V, F, corner, face, smooth=True); E, inv = edges_of(F); b = np.unique(E[np.bincount(inv.reshape(-1)) == 1])
        V, vp, dj, mi = relax(V, F, face['part'], corner['par'], b, 200 if lvl == 1 else 160, B); print('level', lvl, len(V), len(F), round(time.time() - t0, 1), 's')
        np.savez(f'{WORK}/shell{lvl}.npz', v=V, f=F, part=face['part'], par=corner['par'], bnd=b, vp=vp, dj=dj, mirror=mi)
    e = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1); print('edge mm p0.1/50/99.9: %.1f %.1f %.1f' % tuple(np.percentile(e, [0.1, 50, 99.9]) * 1e3))
    d, _ = sd.sample(np.load(WORK + '/sdf_body.npy'), sd.LO, sd.H, V); print('gap to body mm', (np.percentile(d, [0, 1, 50, 99]) * 1e3).round(1)); 
    import cv2; from ortho import ortho
    b0, bf, _, _ = load_body(1); cv2.imwrite(WORK + '/g2.png', np.hstack([ortho([(V, F), (b0, bf)], a, (-.55, .0), (.55, 1.86), 1000) for a in ('front', 'left', 'back')]))

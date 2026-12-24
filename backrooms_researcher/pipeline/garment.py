"""Hazmat coverall: quad pattern topology (torso + 2 sleeves + 2 legs) and smooth shell fitted over the body."""
import numpy as np, scipy.sparse as sp
from skeleton import *; from quadmesh import *; import sdf as sd
N = 32                       # torso columns: 0=left side, 8=front centre, 16=right side, 24=back centre
R_ARM0, R_ARM = 13, 4        # first armhole row, rows spanned
ROWS = 21                    # torso vertex rows (0=hip ring .. 20=neck ring)
LEG_ROWS, ARM_ROWS = 14, 14
PART = dict(torso=0, leg_l=1, leg_r=2, arm_l=3, arm_r=4)

def build_topology():
    V = []; vid = {}; F = []; part = []; par = []            # par: per-corner (u,v) pattern coordinates
    def nv(key, p):
        if key not in vid: vid[key] = len(V); V.append(p)
        return vid[key]
    # --- torso profile (z incl. sole), garment half width, front and back depth ---
    zz = np.array([.80, .90, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.56]); wd = np.array([.205, .212, .202, .192, .197, .207, .212, .205, .16])
    yf = -np.array([.135, .145, .152, .162, .172, .178, .160, .118, .085]); yb = np.array([.120, .145, .130, .098, .105, .130, .145, .130, .115])
    zr = np.concatenate([[.835, .872], np.linspace(.915, 1.345, R_ARM0 - 1), np.linspace(1.392, 1.517, R_ARM)])
    nc = np.array([0, .004, 1.535]); 
    def torso(c, r):
        th = np.pi * 2 * (c % N) / N; x, y = np.cos(th), -np.sin(th)
        top = R_ARM0 + R_ARM
        if r <= top:
            z = zr[r]; w = np.interp(z, zz, wd); d = np.interp(z, zz, -yf if y < 0 else yb); e = 2.5
            q = (abs(x)**e + abs(y)**e)**(-1 / e); p = np.array([x * q * w, y * q * d, z])
            if r == 0: p[2] = .835 - .0 * abs(x)
            if r >= R_ARM0 + 1:      # chest rows bend down toward the front/back
                p[2] -= .035 * (r - R_ARM0) / R_ARM * abs(y)**2
            return p
        t = (r - top) / (ROWS - 1 - top); a = torso(c, top)
        n = nc + [x * .098, y * .100, 0]; n[2] = 1.553 + .032 * y * (1 if y > 0 else 1.5)
        p = a * (1 - t) + n * t; p[2] += .010 * np.sin(np.pi * t) * abs(x); return p
    for r in range(ROWS):
        for c in range(N):
            inside = (R_ARM0 < r < R_ARM0 + R_ARM) and ((c + 1) % N in (0, 1, 2) or c in (15, 16, 17))
            if not inside: nv(('t', c, r), torso(c, r))
    T = lambda c, r: vid[('t', c % N, r)]
    for r in range(ROWS - 1):
        for c in range(N):
            if R_ARM0 <= r < R_ARM0 + R_ARM and (c in (30, 31, 0, 1) or c in (14, 15, 16, 17)): continue
            F.append((T(c, r), T(c, r + 1), T(c + 1, r + 1), T(c + 1, r))); part.append(0)
            par.append([(c, r), (c, r + 1), (c + 1, r + 1), (c + 1, r)])
    # --- crotch strip vertices (back -> front) ---
    cf, cb = np.array(V[T(8, 0)]), np.array(V[T(24, 0)])
    cr = [nv(('x', i), np.array([0, cb[1] + (cf[1] - cb[1]) * t, .835 - .045 * np.sin(np.pi * t)])) for i, t in ((0, .25), (1, .5), (2, .75))]
    J, _, _ = load(); hp, kn, an = (J[k][:3, 3] for k in ('thigh_l', 'calf_l', 'foot_l'))
    leg_c = np.array([[.105, .004, .80], [.118, .004, .70], [.130, .006, .60], [.141, .016, .525], [.153, .028, .44], [.166, .040, .35], [.178, .049, .26], [.184, .052, .20]])
    leg_r = np.array([.108, .104, .096, .088, .086, .087, .080, .078])
    for s, sx in (('l', 1), ('r', -1)):
        rim = [T(8 - i if s == 'l' else 8 + i, 0) for i in range(17)] + cr; prev = rim
        for k in range(1, LEG_ROWS):
            z = .795 + (.262 - .795) * ((k - .4) / (LEG_ROWS - 1.4)); c = np.array([np.interp(-z, -leg_c[:, 2], leg_c[:, a]) for a in range(3)]); rr = np.interp(-z, -leg_c[:, 2], leg_r)
            ring = [nv(('g' + s, i, k), np.array([sx * (c[0] + rr * np.cos(np.pi + (i - 18) * np.pi / 10)), c[1] + rr * np.sin(np.pi + (i - 18) * np.pi / 10), z])) for i in range(20)]
            for i in range(20):
                j = (i + 1) % 20; q = (prev[i], ring[i], ring[j], prev[j]); w = [(i, k - 1), (i, k), (i + 1, k), (i + 1, k - 1)]
                if s == 'r': q, w = q[::-1], w[::-1]
                F.append(q[::-1]); part.append(1 if s == 'l' else 2); par.append(w[::-1])
            prev = ring
    # --- sleeves ---
    a0 = R_ARM0; loop = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (2, 3), (2, 4), (1, 4), (0, 4), (-1, 4), (-2, 4), (-2, 3), (-2, 2), (-2, 1), (-2, 0), (-1, 0)]
    sh, el, wr = (J[k][:3, 3] for k in ('upperarm_l', 'lowerarm_l', 'hand_l'))
    path = np.array([sh + (el - sh) * t for t in (.30, .65, 1.)] + [el + (wr - el) * t for t in (.33, .66, .93)])
    pr = np.array([.092, .082, .073, .070, .062, .054]); L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    for s, sx in (('l', 1), ('r', -1)):
        prev = [T(c if s == 'l' else 16 - c, a0 + r) for c, r in loop]
        for k in range(1, ARM_ROWS):
            t = L[-1] * (k - 1) / (ARM_ROWS - 2); c = np.array([np.interp(t, L, path[:, a]) for a in range(3)]); rr = np.interp(t, L, pr)
            d = np.array([np.interp(t + .02, L, path[:, a]) - np.interp(t - .02, L, path[:, a]) for a in range(3)]); d = norm(d)
            topv = norm(np.array([1, 0, .45]) - d * (np.array([1, 0, .45]) @ d)); fr = np.cross(topv, d); fr = fr if fr[1] < 0 else -fr
            ring = []
            for i in range(16):
                ps = i * np.pi / 8; p = c + rr * (-np.cos(ps) * topv + np.sin(ps) * fr); p[0] *= sx; ring.append(nv(('a' + s, i, k), p))
            for i in range(16):
                j = (i + 1) % 16; q = (prev[i], prev[j], ring[j], ring[i]); w = [(i, k - 1), (i + 1, k - 1), (i + 1, k), (i, k)]
                if s == 'r': q, w = q[::-1], w[::-1]
                F.append(q); part.append(3 if s == 'l' else 4); par.append(w)
            prev = ring
    V, F = np.array(V), np.array(F)
    n = quad_normals(V, F)                                # verify outward orientation on torso
    return V, F, np.array(part), np.array(par, float), vid

def rings(vid, lvl_vid=None):
    """boundary loops at base level"""
    neck = [vid[('t', c, ROWS - 1)] for c in range(N)]
    hem = {s: [vid[('g' + s, i, LEG_ROWS - 1)] for i in range(20)] for s in 'lr'}; cuff = {s: [vid[('a' + s, i, ARM_ROWS - 1)] for i in range(16)] for s in 'lr'}
    return neck, hem, cuff

def fit_shell(V, F, S, off, it=120, lam=.5, proj=.6, fix=None, hold=None):
    """tangential relaxation + projection on the iso-surface sdf = off(x)"""
    L, b = laplace_op(len(V), F); X = V.copy()
    for k in range(it):
        X2 = L @ X; X2 = X + lam * (X2 - X)
        if fix is not None: X2[fix] = V[fix]
        d, G = sd.sample(S, sd.LO, sd.H, X2); g = G / (np.linalg.norm(G, axis=1, keepdims=True) + 1e-9)
        o = off(X2) if callable(off) else off; X2 -= (np.clip(d - o, -.02, .02) * proj)[:, None] * g
        if fix is not None: X2[fix] = V[fix]
        X = X2
    return X

if __name__ == '__main__':
    import sys, cv2; from ortho import ortho
    V, F, part, par, vid = build_topology(); E, inv = edges_of(F); cnt = np.bincount(inv.reshape(-1))
    print('L0 verts', len(V), 'quads', len(F), 'boundary edges', (cnt == 1).sum(), 'nonmanifold', (cnt > 2).sum(), 'euler', len(V) - len(E) + len(F))
    n = quad_normals(V, F); c = V.mean(0); print('outward (torso)', ((V - [0, 0, 0]) * n * [1, 1, 0]).sum(1)[:300].mean() > 0)
    cv2.imwrite(WORK + '/g0.png', np.hstack([ortho([(V, F)], a, (-.55, 0), (.55, 1.86), 1000) for a in ('front', 'left', 'back')]))

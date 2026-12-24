"""Per-limb implicit fields so sleeves/legs are fitted independently of the torso (no webbing)."""
import numpy as np, sys
from skeleton import *; import sdf as sd
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter, gaussian_filter1d
ss = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))
def smin(a, b, k): h = np.clip(.5 + .5 * (b - a) / k, 0, 1); return b * (1 - h) + a * h - k * h * (1 - h)

class Limb:
    """axis polyline + angular radius profile measured from the body (left side; right = mirrored query)"""
    def __init__(s, pts, ref, rmax, nT=48, nA=32, clampx=None):
        s.P = np.array(pts, float); s.L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(s.P, axis=0), axis=1))]); s.ref = np.array(ref, float); s.nT, s.nA = nT, nA; s.rmax = rmax; s.R = None; s.clampx = clampx
    def param(s, X):
        best = np.full(len(X), 1e9); T = np.zeros(len(X)); C = np.zeros_like(X); D = np.zeros_like(X); n = len(s.P) - 1
        for i in range(n):
            a, b = s.P[i], s.P[i + 1]; d = b - a; l = np.linalg.norm(d); d /= l; t = (X - a) @ d
            t = np.clip(t, -1. if i == 0 else 0, l + 1. if i == n - 1 else l); c = a + t[:, None] * d; e = np.linalg.norm(X - c, axis=1); m = e < best
            best[m] = e[m]; T[m] = (s.L[i] + t)[m]; C[m] = c[m]; D[m] = d
        r = X - C; up = s.ref - D * (D @ s.ref)[:, None]; up /= np.linalg.norm(up, axis=1, keepdims=True); sd_ = np.cross(D, up)
        return T, np.arctan2((r * sd_).sum(1), (r * up).sum(1)), best, C, D
    def measure(s, S):
        t = np.linspace(0, s.L[-1], s.nT); a = np.linspace(-np.pi, np.pi, s.nA, endpoint=False); R = np.zeros((s.nT, s.nA))
        for i, tt in enumerate(t):
            k = min(np.searchsorted(s.L, tt, 'right') - 1, len(s.P) - 2); d = norm(s.P[k + 1] - s.P[k]); c = s.P[k] + d * (tt - s.L[k]); up = norm(s.ref - d * (d @ s.ref)); sdv = np.cross(d, up)
            dirs = np.cos(a)[:, None] * up + np.sin(a)[:, None] * sdv; r = np.linspace(.01, s.rmax, 70); X = c + dirs[:, None] * r[None, :, None]
            dv = sd.sample(S, sd.LO, sd.H, X.reshape(-1, 3))[0].reshape(s.nA, -1); out = dv > 0
            if s.clampx is not None: out |= X[..., 0] < s.clampx
            R[i] = np.where(out.any(1), r[np.argmax(out, 1)], s.rmax)
        R = gaussian_filter1d(R, 1.2, axis=1, mode='wrap'); s.R = gaussian_filter1d(R, 1.5, axis=0, mode='nearest'); return s
    def phi(s, X):
        T, A, r, C, D = s.param(X); ti = np.clip(T / s.L[-1] * (s.nT - 1), 0, s.nT - 1.001); ai = ((A + np.pi) / (2 * np.pi) * s.nA) % s.nA
        i, j = ti.astype(int), ai.astype(int) % s.nA; ft, fa = ti - i, ai - np.floor(ai); j1 = (j + 1) % s.nA
        R = (s.R[i, j] * (1 - fa) + s.R[i, j1] * fa) * (1 - ft) + (s.R[i + 1, j] * (1 - fa) + s.R[i + 1, j1] * fa) * ft
        g = (X - C) / (r[:, None] + 1e-9); return r - R, g, T

def make_limbs():
    J, _, _ = load(); S = np.load(f'{WORK}/sdf_body.npy'); p = {k: J[k][:3, 3] for k in J}
    arm = Limb([p['upperarm_l'], p['lowerarm_l'], p['hand_l']], [1, 0, .3], .072).measure(S)
    leg = Limb([p['thigh_l'], p['calf_l'], p['foot_l']], [0, -1, 0], .115, clampx=.006).measure(S); return arm, leg

def torso_sdf(arm):
    v, f, _, _ = load_body(2); ph = np.full(len(v), 1.); T = np.zeros(len(v))
    for sx in (1, -1):
        m = v[:, 0] * sx > .1; q = v[m] * [sx, 1, 1]; a, _, t = arm.phi(q); ph[m] = a; T[m] = t
    keep = ~((T > .055) & (ph < .02) & (np.abs(v[:, 0]) > .17)); g = sd.grid_points(); P = g.reshape(-1, 3)
    d, _ = cKDTree(v[keep]).query(P, workers=-1, distance_upper_bound=.10); d[~np.isfinite(d)] = .10
    S = np.load(f'{WORK}/sdf_body.npy').ravel(); ins = S < 0
    c = ins & (np.abs(P[:, 0]) > .15); q = P[c] * np.array([1, 1, 1]); q[:, 0] = np.abs(q[:, 0]); a, _, t = arm.phi(q); rem = np.zeros(len(P), bool); rem[np.where(c)[0][(t > .055)]] = True
    out = np.where(ins & ~rem, -d, d); return gaussian_filter(out.reshape(S.reshape(tuple(sd.DIM)).shape), 2.2).astype(np.float32)

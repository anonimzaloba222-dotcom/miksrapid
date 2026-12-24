"""Analytic, anatomically placed skin weights for shells around the body (suit, body collider), then Laplacian-smoothed."""
import numpy as np
from skeleton import *; from fields import Limb, ss
from quadmesh import laplace_op
J, PAR, ORD = load(); BI = {n: i for i, n in enumerate(ORD)}; NB = len(ORD); P = {k: J[k][:3, 3] for k in J}

def chain_w(t, knots):
    """piecewise smooth partition of unity along a parameter. knots: [(center, bone)]"""
    c = np.array([k[0] for k in knots]); out = {}; n = len(c)
    for i in range(n):
        w = np.ones_like(t)
        if i > 0: w = np.minimum(w, ss(c[i - 1], c[i], t))
        if i < n - 1: w = np.minimum(w, 1 - ss(c[i], c[i + 1], t))
        out[knots[i][1]] = out.get(knots[i][1], 0) + w
    return out

def arm_weights(T, s, Lu, Lf):
    """T = distance along shoulder-elbow-wrist axis. twist bones carry the skin between joints."""
    e = Lu; w = {}
    def add(n, v): w[n] = w.get(n, 0) + v
    el = ss(e - .052, e + .052, T); up, lo = 1 - el, el
    u = chain_w(T, [(Lu * .30, f'upperarm_twist_01_{s}'), (Lu * .64, f'upperarm_twist_02_{s}'), (Lu * .92, f'upperarm_{s}')]); [add(k, v * up) for k, v in u.items()]
    wr = ss(Lu + Lf - .030, Lu + Lf + .018, T)
    f = chain_w(T - Lu, [(Lf * .10, f'lowerarm_{s}'), (Lf * .40, f'lowerarm_twist_02_{s}'), (Lf * .74, f'lowerarm_twist_01_{s}')]); [add(k, v * lo * (1 - wr)) for k, v in f.items()]
    add(f'hand_{s}', lo * wr); return w
def leg_weights(T, s, Lt, Lc):
    k = ss(Lt - .062, Lt + .062, T); w = {}
    def add(n, v): w[n] = w.get(n, 0) + v
    u = chain_w(T, [(Lt * .28, f'thigh_twist_01_{s}'), (Lt * .62, f'thigh_twist_02_{s}'), (Lt * .92, f'thigh_{s}')]); [add(a, v * (1 - k)) for a, v in u.items()]
    an = ss(Lt + Lc - .045, Lt + Lc + .02, T)
    f = chain_w(T - Lt, [(Lc * .10, f'calf_{s}'), (Lc * .40, f'calf_twist_02_{s}'), (Lc * .74, f'calf_twist_01_{s}')]); [add(a, v * k * (1 - an)) for a, v in f.items()]
    add(f'foot_{s}', k * an); return w
def spine_weights(z):
    k = [(P['pelvis'][2] + .010, 'pelvis'), (P['spine_01'][2] + .032, 'spine_01'), (P['spine_02'][2] + .036, 'spine_02'), (P['spine_03'][2] + .040, 'spine_03'), (P['spine_04'][2] + .050, 'spine_04'), (P['spine_05'][2] + .055, 'spine_05'),
         (P['neck_01'][2] + .030, 'neck_01'), (P['neck_02'][2] + .028, 'neck_02'), (P['head'][2] + .025, 'head')]
    return chain_w(z, k)

def suit_weights(X, F, vp, dj, smooth=28):
    n = len(X); W = np.zeros((n, NB)); limbs = {}
    for s, sx in (('l', 1), ('r', -1)):
        S = np.array([sx, 1, 1]); q = X * S
        A = Limb([P['upperarm_l'], P['lowerarm_l'], P['hand_l']], [1, 0, .3], .07); G = Limb([P['thigh_l'], P['calf_l'], P['foot_l']], [0, -1, 0], .1)
        Ta = A.param(q)[0]; Tl = G.param(q)[0]; limbs[s] = (Ta, Tl, A.L, G.L)
    # torso column: spine + clavicles
    z = X[:, 2] - .10 * np.clip(-X[:, 1], 0, .2) * 0; sp_ = spine_weights(z); T = np.zeros((n, NB))
    for k, v in sp_.items():
        k2 = 'neck_01' if k in ('neck_02', 'head') else k; T[:, BI[k2]] += v
    T[:, BI['neck_01']] *= .55; T[:, BI['spine_05']] += 1 - T.sum(1)
    for s, sx in (('l', 1), ('r', -1)):
        ax = X[:, 0] * sx; c = ss(.045, .165, ax) * ss(1.37, 1.485, X[:, 2]) * .85; T *= (1 - c)[:, None]; T[:, BI[f'clavicle_{s}']] += c
    W += T
    for s, sx, pa, pl in (('l', 1, 3, 1), ('r', -1, 4, 2)):
        Ta, Tl, LA, LG = limbs[s]; ax = X[:, 0] * sx
        # shoulder: 50/50 on the armhole seam, fading over ~9 cm to each side
        wa = np.where(vp == pa, .5 + .5 * ss(0, .085, dj), .5 - .5 * ss(0, .085, dj)) * (ax > .1) * ((X[:, 2] > 1.15) | (vp == pa)); wa = np.where((vp != pa) & (vp != 0), 0, wa)
        Wa = np.zeros((n, NB)); [Wa.__setitem__((slice(None), BI[k]), v) for k, v in arm_weights(np.maximum(Ta, .06), s, LA[1], LA[2] - LA[1]).items()]
        W = W * (1 - wa)[:, None] + Wa * wa[:, None]
        # hip: transition follows the inguinal line in front, trochanter at the side, lower on the seat
        zc = .872 + .098 * np.clip(ax / .10, 0, 1.25) - .035 * ss(.02, .12, X[:, 1]); wl = ss(-.085, .075, zc - X[:, 2]); mid = ss(-.022, .022, ax); wl = np.where(vp == pl, np.maximum(wl, ss(.0, .06, .79 - X[:, 2])) , wl) * np.where(vp == pl, np.maximum(mid, ss(.02, .06, dj)), mid)
        wl = np.where((vp == 0) | (vp == pl), wl, 0)
        Wl = np.zeros((n, NB)); [Wl.__setitem__((slice(None), BI[k]), v) for k, v in leg_weights(np.maximum(Tl, .05), s, LG[1], LG[2] - LG[1]).items()]
        W = W * (1 - wl)[:, None] + Wl * wl[:, None]
    W /= W.sum(1, keepdims=True); L, _ = laplace_op(n, F)
    for _ in range(smooth): W += .6 * (L @ W - W)
    W[W < 2e-3] = 0; return W / W.sum(1, keepdims=True)

def prune(W, k=8):
    """keep k strongest influences"""
    idx = np.argsort(-W, 1)[:, :k]; w = np.take_along_axis(W, idx, 1); w[w < .004] = 0; w /= w.sum(1, keepdims=True); return idx, w

# ---------------------------------------------------------------- posing (local rotations relative to the reference pose)
def rot(axis, deg):
    a = norm(axis); t = np.radians(deg); K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]]); return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K
def fk(loc=None, trans=None):
    """loc: bone -> 3x3 rotation applied in the bone's local reference frame. Returns world matrices and skinning matrices"""
    loc = loc or {}; trans = trans or {}; G = {}; B = {}
    for b in ORD:
        p = PAR[b]; ref = np.linalg.inv(J[p]) @ J[b] if p else J[b]; m = ref.copy()
        if b in loc: m = m @ mat([0, 0, 0], loc[b])
        if b in trans: m[:3, 3] += trans[b]
        G[b] = G[p] @ m if p else m; B[b] = G[b] @ np.linalg.inv(J[b])
    return G, np.stack([B[b] for b in ORD])
def add_twists(loc):
    """distribute roll to the twist bones exactly like the UE mannequin rig does"""
    loc = dict(loc)
    for s in 'lr':
        for b, tw, sg in ((f'upperarm_{s}', (f'upperarm_twist_01_{s}', f'upperarm_twist_02_{s}'), (-.67, -.33)), (f'thigh_{s}', (f'thigh_twist_01_{s}', f'thigh_twist_02_{s}'), (-.67, -.33)),
                          (f'hand_{s}', (f'lowerarm_twist_01_{s}', f'lowerarm_twist_02_{s}'), (.67, .33)), (f'foot_{s}', (f'calf_twist_01_{s}', f'calf_twist_02_{s}'), (.67, .33))):
            if b not in loc: continue
            a = twist_x(loc[b])
            for t, k in zip(tw, sg): loc[t] = rot([1, 0, 0], a * k)
    return loc
def twist_x(R):
    """signed roll angle (deg) about local X (swing-twist decomposition)"""
    w = np.sqrt(max(0, 1 + R[0, 0] + R[1, 1] + R[2, 2])) / 2; x = (R[2, 1] - R[1, 2]) / (4 * w + 1e-9); a = 2 * np.degrees(np.arctan2(x, w)); return (a + 180) % 360 - 180
def lbs(X, W, B): M = np.einsum('vb,bij->vij', W, B); return np.einsum('vij,vj->vi', M[:, :3, :3], X) + M[:, :3, 3]

if __name__ == '__main__':
    import sys, cv2; from ortho import ortho
    d = np.load(f'{WORK}/shell2.npz'); X, F = d['v'], d['f']; W = suit_weights(X, F, d['vp'], d['dj']); np.save(f'{WORK}/w_shell2.npy', W.astype(np.float32))
    print('influences', (W > 0).sum(1).max(), 'min sum', W.sum(1).min(), 'bones used', (W.max(0) > 0).sum())
    # crouch-like test: thighs 95 deg, knees 110, elbows 80, arms raised 40
    Z = [0, 0, 1]; pose = {}
    for s in 'lr': pose.update({f'thigh_{s}': rot(Z, 85), f'calf_{s}': rot(Z, -105), f'lowerarm_{s}': rot(Z, -80), f'upperarm_{s}': rot(Z, -35)})
    _, B = fk(add_twists(pose)); Y = lbs(X, W, B); col = [(200, 190, 180)]
    im = [ortho([(Y, F)], a, (-.7, .2), (.7, 1.7), 800) for a in ('front', 'left', 'back')]; cv2.imwrite(WORK + '/w0.png', np.hstack(im))

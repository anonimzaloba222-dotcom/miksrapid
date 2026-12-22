"""Garments derived from the body surface (so they inherit its weights), then loosened, draped and wrinkled."""
import numpy as np, bpy, mathutils
from mathutils.bvhtree import BVHTree
from scipy.spatial import cKDTree
import geo
from geo import Mesh, smoothstep, fbm, vnoise
from body import HEAD, BI

SIDES = 'lr'
def nrm(v): return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)

def seg(P, a, b):
    d = HEAD[b] - HEAD[a]; L = np.linalg.norm(d); d = d / L
    t = (P - HEAD[a]) @ d
    r = P - HEAD[a] - t[:, None] * d
    return t, r, L, d

def loosen(body, m, offset, iters, minclear, rounds=2):
    N = m.normals()
    off = offset(m.V) if callable(offset) else np.full(len(m.V), offset)
    m.V += N * off[:, None]
    mc = minclear(m.V) if callable(minclear) else np.full(len(m.V), minclear)
    for _ in range(rounds):
        m.smooth(iters)
        sd, n = body.signed(m.V)
        m.V += n * np.clip(mc - sd, 0, None)[:, None]
    m.smooth(2)
    sd, n = body.signed(m.V)
    m.V += n * np.clip(mc * .8 - sd, 0, None)[:, None]
    return m

def tube_profile(body, m, a, b, prof, weight_names, blend=1.0):
    """push vertices around the bone a->b out to at least the given radius profile [(t01, radius)]"""
    side = a[-1]
    t, r, L, d = seg(m.V, a, b)
    w = body.weight([n + side for n in weight_names], m.W)
    ts, rs = zip(*prof)
    R = np.interp(t / L, ts, rs)
    cur = np.linalg.norm(r, axis=1)
    inside = (t / L > ts[0]) & (t / L < ts[-1]) & (w > .25) & (cur < .2)
    k = np.where(inside, smoothstep(.25, .7, w) * blend, 0)
    new = cur + np.clip(R - cur, 0, None) * k
    m.V += nrm(r) * (new - cur)[:, None]

def folds(P, centre, axis, sigma, lam, amp, seed, twist=1.0, side_dir=None, side_bias=0.0):
    """irregular compression ridges around a joint; returns outward displacement in metres"""
    axis = axis / np.linalg.norm(axis)
    d = P - centre
    s = d @ axis
    r = d - s[:, None] * axis
    u = nrm(np.cross(axis, [0, 0, 1.0])); v = np.cross(axis, u)
    th = np.arctan2(r @ v, r @ u)
    env = np.exp(-(s / sigma) ** 2) * smoothstep(.17, .11, np.linalg.norm(r, axis=1))
    ph = 2 * np.pi * s / lam + 3.2 * (fbm(P, 14, 3, seed) - .5) * 2 + twist * np.sin(th + seed)
    ridge = (.5 + .5 * np.sin(ph)) ** 2.2
    patchy = smoothstep(.25, .7, fbm(P, 11, 2, seed + 9))
    a = amp * env * (.45 + .85 * patchy)
    if side_dir is not None:
        a = a * (1 + side_bias * np.clip(nrm(r) @ side_dir, -1, 1))
    return a * ridge

def wrinkle_field(P, kind):
    d = np.zeros(len(P))
    if kind == 'jacket':
        for k in SIDES:
            sh, el, ha = HEAD['upperarm_' + k], HEAD['lowerarm_' + k], HEAD['hand_' + k]
            ax = nrm(ha - sh)
            d += folds(P, el, ax, .075, .043, .011, 3 if k == 'l' else 4, 1.3)
            d += folds(P, el * .15 + ha * .85, ax, .05, .030, .006, 5 if k == 'l' else 6)
            d += folds(P, sh * .65 + el * .35, nrm(el - sh + [0, .3, 0]), .07, .06, .007, 7 if k == 'l' else 8, 2.0)
            sgn = 1 if k == 'l' else -1
            d += folds(P, np.array([sgn * .15, 1.33, 0.0]), nrm(np.array([sgn * .55, .85, 0])), .06, .045, .006, 11, 1.5)
        d += folds(P, np.array([0, 1.07, 0.0]), np.array([.12, 1.0, 0]), .085, .052, .010, 13, 1.6)
        d += (fbm(P * [1.6, .7, 1.6], 11, 3, 21) - .45) * .013
    else:
        for k in SIDES:
            hip, kn, an = HEAD['thigh_' + k], HEAD['calf_' + k], HEAD['foot_' + k]
            d += folds(P, kn, nrm(an - hip), .085, .048, .009, 23 if k == 'l' else 24, 1.2)
            d += folds(P, np.array([an[0], .285, an[2]]), np.array([0, 1.0, .12]), .065, .036, .011, 25 if k == 'l' else 26, 1.8)
            sgn = 1 if k == 'l' else -1
            d += folds(P, np.array([sgn * .075, .90, .03]), nrm(np.array([sgn * .45, -.9, 0])), .075, .045, .007, 27 if k == 'l' else 28, .6)
        d += (fbm(P * [1.6, .8, 1.6], 12, 3, 31) - .45) * .009
    return d

def jacket(body):
    m = body.mesh.copy()
    V = m.V; y = V[:, 1]
    arm = body.arm(m.W)
    f = np.maximum(.925 - y, y - body.neckline(V, 1.525, 1.46))
    for k in SIDES:
        t, r, L, _ = seg(V, 'lowerarm_' + k, 'hand_' + k)
        side = (V[:, 0] > 0) == (k == 'l')
        hand = side & (arm > .5) & (t > 0)
        f = np.where(hand, np.maximum(t - .90 * L, -1 + 0 * t + np.where(t > 0, y * 0, 0)), f)
    f = np.where(body.weight(['head'], m.W) > .5, .05, f)
    f = np.where((body.weight(['thigh', 'calf'], m.W) > .5) & (y < .9), .1, f)
    gap = smoothstep(1.20, 1.47, y) * .062 - .004
    f = np.where(V[:, 2] > .02, np.maximum(f, gap - np.abs(V[:, 0])), f)
    m = m.clip(f)
    torso = lambda P: 1 - smoothstep(.17, .24, np.abs(P[:, 0]))
    loosen(body, m, lambda P: .012 + .010 * torso(P) - .006 * smoothstep(1.40, 1.50, P[:, 1]), 14,
           lambda P: .009 + .007 * torso(P) - .004 * smoothstep(1.40, 1.50, P[:, 1]))
    for k in SIDES:
        tube_profile(body, m, 'upperarm_' + k, 'lowerarm_' + k, [(.15, .058), (.45, .064), (1.05, .053)], ['upperarm_', 'lowerarm_'])
        tube_profile(body, m, 'lowerarm_' + k, 'hand_' + k, [(-.05, .053), (.45, .056), (.78, .048), (.95, .036)], ['upperarm_', 'lowerarm_'])
    # straight hang of the hem instead of following the waist
    P = m.V
    k = smoothstep(1.34, 1.2, P[:, 1]) * (1 - smoothstep(.3, .6, body.arm(m.W)))
    q = np.sqrt((P[:, 0] / .176) ** 2 + ((P[:, 2] - .004) / .140) ** 2)
    grow = np.clip(1 / (q + 1e-6), 1, 1.6)
    P[:, 0] *= 1 + (grow - 1) * k; P[:, 2] = .004 + (P[:, 2] - .004) * (1 + (grow - 1) * k)
    m.smooth(4)
    N = m.normals()
    edge = np.zeros(len(m.V))
    bv = np.array(sorted({a for a, _, _ in m.boundary()}))
    edge = cKDTree(m.V[bv]).query(m.V)[0]
    d = wrinkle_field(m.V, 'jacket') * smoothstep(.004, .03, edge)
    d += .0035 * smoothstep(.026, .014, edge)                    # raised hem / placket band
    d += .010 * np.exp(-((m.V[:, 1] - .955) / .02) ** 2) * (1 - smoothstep(.3, .6, body.arm(m.W)))   # hem cord bunching
    m.V += N * d[:, None]
    sd, n = body.signed(m.V); m.V += n * np.clip(.006 - sd, 0, None)[:, None]
    return m.rim(.006)

def trousers(body):
    m = body.mesh.copy()
    y = m.V[:, 1]
    f = np.maximum(y - 1.035, .175 - y)
    f = np.where(body.arm(m.W) > .3, .1, f)
    m = m.clip(f)
    loosen(body, m, lambda P: .008 + .008 * smoothstep(.95, .75, P[:, 1]), 10, .006)
    for k in SIDES:
        tube_profile(body, m, 'thigh_' + k, 'calf_' + k, [(.12, .082), (.3, .091), (.75, .075), (1.02, .068)], ['thigh_', 'calf_'])
        tube_profile(body, m, 'calf_' + k, 'foot_' + k, [(-.02, .068), (.3, .069), (.55, .072), (.66, .079), (.74, .064), (.90, .052)], ['thigh_', 'calf_', 'foot_'])
    P = m.V
    # keep the two legs apart below the crotch
    lw = body.weight(['thigh_l', 'calf_l', 'foot_l'], m.W); rw = body.weight(['thigh_r', 'calf_r', 'foot_r'], m.W)
    low = P[:, 1] < .83
    P[:, 0] = np.where(low & (lw > rw), np.maximum(P[:, 0], .010), P[:, 0])
    P[:, 0] = np.where(low & (rw > lw), np.minimum(P[:, 0], -.010), P[:, 0])
    m.smooth(3)
    N = m.normals()
    bv = np.array(sorted({a for a, _, _ in m.boundary()}))
    edge = cKDTree(m.V[bv]).query(m.V)[0]
    d = wrinkle_field(m.V, 'legs') * smoothstep(.004, .025, edge)
    d += .004 * smoothstep(.04, .025, edge) * (m.V[:, 1] > .9)       # waistband
    m.V += N * d[:, None]
    sd, n = body.signed(m.V); m.V += n * np.clip(.004 - sd, 0, None)[:, None]
    return m.rim(.005)

def shirt(body):
    m = body.mesh.copy()
    V = m.V
    f = np.maximum(1.12 - V[:, 1], V[:, 1] - body.neckline(V, 1.52, 1.45))
    f = np.maximum(f, np.abs(V[:, 0]) - .12)
    f = np.maximum(f, -.0 - V[:, 2])
    f = np.where(body.arm(m.W) > .4, .1, f)
    m = m.clip(f)
    loosen(body, m, .006, 6, .0045)
    m.V += m.normals() * ((fbm(m.V * [2.5, 1, 1], 18, 3, 41) - .4) * .005)[:, None]
    sd, n = body.signed(m.V); m.V += n * np.clip(.004 - sd, 0, None)[:, None]
    return m.rim(.003)

def gloves(body):
    m = body.mesh.copy()
    hw = body.handw(m.W)
    f = np.where(hw > .02, body.tipness(m.W) - .52, 1.0)
    for k in SIDES:
        t, r, L, _ = seg(m.V, 'lowerarm_' + k, 'hand_' + k)
        side = (m.V[:, 0] > 0) == (k == 'l')
        cuff = side & (body.arm(m.W) > .5) & (t > 0)
        f = np.where(cuff, np.maximum(.80 * L - t, np.where(hw > .02, body.tipness(m.W) - .52, -1)), f)
    m = m.clip(f)
    N = m.normals()
    t_wrist = np.minimum.reduce([np.linalg.norm(m.V - HEAD['hand_' + k], axis=1) for k in SIDES])
    m.V += N * (.0021 + .004 * np.exp(-(t_wrist / .03) ** 2) + .0018 * np.exp(-((t_wrist - .045) / .008) ** 2))[:, None]
    return m.rim(.0022)

class Surface:
    """ray / nearest queries on a garment, carrying its weights"""
    def __init__(s, *meshes):
        s.m = geo.merge(list(meshes))
        T, _ = s.m.tris()
        s.bvh = BVHTree.FromPolygons([mathutils.Vector(v) for v in s.m.V], T.tolist())
        s.kd = cKDTree(s.m.V)
    def ray(s, o, d):
        hit = s.bvh.ray_cast(mathutils.Vector(o), mathutils.Vector(d))
        return None if hit[0] is None else np.array(hit[0])
    def nearest(s, p):
        loc, n, i, _ = s.bvh.find_nearest(mathutils.Vector(p))
        return np.array(loc), np.array(n)
    def weights(s, P):
        d, i = s.kd.query(P, k=6)
        w = 1 / (d + .004); w /= w.sum(1, keepdims=True)
        return (s.m.W[i] * w[..., None]).sum(1)
    def morph(s, key, P):
        d, i = s.kd.query(P)
        return s.m.M.get(key, np.zeros_like(s.m.V))[i]

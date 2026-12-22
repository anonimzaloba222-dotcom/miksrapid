"""CMU BVH -> survivor skeleton retargeting, loop extraction, foot locking, arm clearance.
Run:  python build.py   (CMU_DIR env var = folder with the BVH takes)"""
import os
import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
import bvh
from rig import *

CMU = os.environ.get('CMU_DIR', '/tmp/claude-0/s/455328683402/scratchpad/dl/anim/bvh')
FPS = 30
rig = Rig(); I = rig.i; NB = len(rig.names)
SIDES = (('l', 'Left', 1), ('r', 'Right', -1))
SPINE = {'pelvis': 'Hips', 'spine_01': 'LowerBack', 'spine_02': 'Spine', 'spine_03': 'Spine1', 'neck_01': 'Neck1', 'head': 'Head'}
LEG = np.linalg.norm(rig.h('calf_l') - rig.h('thigh_l')) + np.linalg.norm(rig.h('foot_l') - rig.h('calf_l'))
# sole contact points relative to ankle (rest): heel, ball, toe tip
def sole(s):
    a = rig.h('foot_' + s); b = rig.h('ball_' + s)
    return np.array([[0, -a[1], -0.055], [b[0]-a[0], -a[1], b[2]-a[2]], [b[0]-a[0], -a[1], b[2]-a[2]+0.075]])

_cache = {}
def take(name):
    if name not in _cache: _cache[name] = bvh.load(f'{CMU}/{name}.bvh', FPS)
    return _cache[name]

def src_dir(m, J, a, b):
    """rest-pose (all rotations zero) direction from joint a to joint b"""
    v = np.zeros(3); k = J[b]
    while k != J[a]:
        v = v + m['offset'][k]; k = m['parent'][k]
    return norm(v)

def align_table(m, J):
    """C[bone]: rotation taking target rest pose to the source zero pose."""
    C = {}; fwd = np.array([0, 0, 1.0]); up = np.array([0, 1.0, 0])
    for s, S, sgn in SIDES:
        h = rig.h
        for tb, tc, sa, sb in (('thigh', 'calf', 'UpLeg', 'Leg'), ('calf', 'foot', 'Leg', 'Foot')):
            C[f'{tb}_{s}'] = frame(src_dir(m, J, S+sa, S+sb), fwd) @ frame(h(f'{tc}_{s}')-h(f'{tb}_{s}'), fwd).T
        tf = (h(f'ball_{s}') - h(f'foot_{s}')) * [1, 0, 1]; sf = src_dir(m, J, S+'Foot', S+'ToeBase') * [1, 0, 1]
        C[f'foot_{s}'] = C[f'ball_{s}'] = frame(sf, up) @ frame(tf, up).T
        ua = h(f'lowerarm_{s}') - h(f'upperarm_{s}'); fa = h(f'hand_{s}') - h(f'lowerarm_{s}')
        sua = src_dir(m, J, S+'Arm', S+'ForeArm'); sfa = src_dir(m, J, S+'ForeArm', S+'Hand')
        # secondary = direction the elbow flexes (forward in both rest poses)
        C[f'upperarm_{s}'] = frame(sua, fwd) @ frame(ua, fwd).T
        along = norm(h(f'middle_01_{s}') - h(f'hand_{s}'))
        n = palm_normal(s)
        C[f'hand_{s}'] = frame(sfa, -up) @ frame(along, n).T
        C[f'lowerarm_{s}'] = frame(sfa, -up) @ frame(fa, n).T
    return C

def palm_normal(s):
    h = rig.h
    along = h(f'middle_01_{s}') - h(f'hand_{s}'); across = h(f'index_01_{s}') - h(f'pinky_01_{s}')
    n = norm(np.cross(along, across))
    if n @ (h(f'thumb_02_{s}') - h(f'index_01_{s}')) < 0: n = -n
    return n

def retarget(name, a=0, b=None, face=None):
    """Raw retarget of frames [a,b) of a take. Returns dict of world rotation deltas etc. (world space, root motion kept)."""
    m = take(name); J = {n: k for k, n in enumerate(m['names'])}
    b = len(m['P']) if b is None else b
    P = m['P'][a:b].copy(); R = m['R'][a:b].copy(); F = len(P)
    src_leg = sum(np.linalg.norm(m['offset'][J[x]]) for x in ('LeftLeg', 'LeftFoot'))
    s = LEG / src_leg
    P *= s
    lat = P[:, J['LeftUpLeg']] - P[:, J['RightUpLeg']]
    fy = np.arctan2(*np.cross(norm(lat*[1, 0, 1]), [0, 1, 0])[:, [0, 2]].T)
    fy = np.unwrap(fy)
    if face is None: face = np.arctan2(np.sin(fy).mean(), np.cos(fy).mean())
    Q = yaw(-face); P = P @ Q.T; R = Q @ R; fy = fy - face
    # floor from the whole take so that airborne segments keep their height
    full = m['P'] * s
    floor = np.percentile(np.minimum(full[:, J['LeftToeBase'], 1], full[:, J['RightToeBase'], 1]), 4)
    P[:, :, 1] -= floor
    P[:, :, [0, 2]] -= P[0, 0, [0, 2]].copy()
    C = align_table(m, J)
    D = np.tile(np.eye(3), (F, NB, 1, 1))
    srcmap = dict(SPINE)
    for sd, S, _ in SIDES:
        for tb, sb in (('thigh', 'UpLeg'), ('calf', 'Leg'), ('foot', 'Foot'), ('ball', 'ToeBase'), ('clavicle', 'Shoulder'),
                       ('upperarm', 'Arm'), ('lowerarm', 'ForeArm'), ('hand', 'Hand')):
            srcmap[f'{tb}_{sd}'] = S + sb
    for j, n in enumerate(rig.names):
        if n in srcmap: D[:, j] = R[:, J[srcmap[n]]] @ C.get(n, np.eye(3))
        elif rig.parent[j] >= 0: D[:, j] = D[:, rig.parent[j]]
    # damp the (noisy) CMU toe, wrist and clavicle channels
    for sd, _, _ in SIDES:
        D[:, I[f'ball_{sd}']] = blend_rot(D[:, I[f'foot_{sd}']], D[:, I[f'ball_{sd}']], 0.35)
    for sd, _, _ in SIDES:
        for child, par, k in ((f'hand_{sd}', f'lowerarm_{sd}', 0.45), (f'clavicle_{sd}', 'spine_03', 0.5)):
            base = D[:, I[par]]
            if child.startswith('hand'):
                # rest relation hand/forearm under the alignment
                base = D[:, I[par]] @ (C[par].T @ C[child])
            D[:, I[child]] = blend_rot(base, D[:, I[child]], k)
        for fb in rig.names:
            if fb.split('_')[0] in ('thumb', 'index', 'middle', 'ring', 'pinky') and fb.endswith('_'+sd):
                D[:, I[fb]] = D[:, I[f'hand_{sd}']]
    hip_off = rig.h('pelvis') - (rig.h('thigh_l') + rig.h('thigh_r'))/2
    hips = (P[:, J['LeftUpLeg']] + P[:, J['RightUpLeg']]) / 2
    pelvis = hips + D[:, I['pelvis']] @ hip_off
    src = {k: P[:, J[S+x]] for sd, S, _ in SIDES for k, x in ((f'ankle_{sd}', 'Foot'), (f'toe_{sd}', 'ToeBase'))}
    return dict(D=D, pelvis=pelvis, fy=fy, src=src, F=F, root=P[:, 0], face=face)

# ---------------------------------------------------------------- quaternions
def m2q(M):
    from scipy.spatial.transform import Rotation
    sh = M.shape[:-2]; return Rotation.from_matrix(M.reshape(-1, 3, 3)).as_quat().reshape(sh+(4,))
def q2m(q):
    from scipy.spatial.transform import Rotation
    sh = q.shape[:-1]; return Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(sh+(3, 3))
def blend_rot(A, B, k):
    """geodesic blend, A at k=0"""
    from scipy.spatial.transform import Rotation
    A, B = np.broadcast_arrays(A, B); sh = A.shape
    d = Rotation.from_matrix((A.swapaxes(-1, -2) @ B).reshape(-1, 3, 3)).as_rotvec()
    k = np.broadcast_to(k, sh[:-2]).reshape(-1, 1)
    return (A.reshape(-1, 3, 3) @ Rotation.from_rotvec(d*k).as_matrix()).reshape(sh)

def to_local(D):
    L = D.copy()
    for j, p in enumerate(rig.parent):
        if p >= 0: L[:, j] = D[:, p].swapaxes(1, 2) @ D[:, j]
    return L
def to_world(L):
    D = L.copy()
    for j, p in enumerate(rig.parent):
        if p >= 0: D[:, j] = D[:, p] @ L[:, j]
    return D

def smooth(x, sig, loop):
    return gaussian_filter1d(x, sig, axis=0, mode='wrap' if loop else 'nearest')

# ---------------------------------------------------------------- loop search
def find_cycle(name, t0, t1, dmin, dmax):
    """best (i,j) frame pair inside [t0,t1] s with matching pose and velocity, dmin<=period<=dmax"""
    r = retarget(name)
    D = r['D']; hips = r['pelvis']
    Y = yaw(-r['fy'])
    bones = [I[n] for n in rig.names if n.split('_')[0] in ('thigh', 'calf', 'foot', 'upperarm', 'lowerarm', 'spine', 'head')]
    pos = rig.fk(D, hips)
    rel = np.einsum('fij,fbj->fbi', Y, pos[:, bones] - hips[:, None])
    feat = np.concatenate([rel.reshape(len(rel), -1), hips[:, 1:2]*3], 1)
    vel = np.gradient(feat, axis=0)*5
    best = None
    for i in range(int(t0*FPS), min(int(t1*FPS), len(feat))):
        for j in range(i+int(dmin*FPS), min(i+int(dmax*FPS)+1, int(t1*FPS)+1, len(feat)-1)):
            c = np.sum((feat[i]-feat[j])**2) + np.sum((vel[i]-vel[j])**2)
            if best is None or c < best[0]: best = (c, i, j)
    return best[1], best[2]

def crossfade_loop(L, pelvis, N):
    """L/pelvis hold N+M frames of a cycle of period N: fade the M spare frames into the start."""
    M = len(L)-N
    if M < 4: return close_loop(L[:N+1].copy(), pelvis[:N+1])
    u = np.arange(M)/M; u = u*u*(3-2*u)
    out = L[:N].copy(); out[:M] = blend_rot(L[N:], L[:M], np.broadcast_to(u[:, None], L[:M].shape[:2]))
    p = pelvis[:N].copy(); p[:M] = pelvis[N:]*(1-u[:, None]) + pelvis[:M]*u[:, None]
    return out, p

def close_loop(L, pelvis):
    """L local rotations for N+1 frames (last should equal first): distribute the residual, drop last."""
    N = len(L)-1
    w = (np.arange(N+1)/N)[:, None]
    for j in range(NB):
        L[:, j] = blend_rot(L[:, j], L[:, j] @ (L[N, j].T @ L[0, j]), w[:, 0])
    pelvis = pelvis + w * (pelvis[0]-pelvis[N])
    return L[:N], pelvis[:N]

# ---------------------------------------------------------------- foot contacts + IK
def runs(mask, loop):
    """list of (start, length) of True runs; cyclic if loop"""
    N = len(mask)
    if mask.all(): return [(0, N)]
    off = int(np.argmin(mask)) if loop else 0
    m = np.roll(mask, -off); out = []; k = 0
    while k < N:
        if m[k]:
            e = k
            while e < N and m[e]: e += 1
            out.append(((k+off) % N if loop else k, e-k)); k = e
        else: k += 1
    return out

def clean_mask(m, loop, gap=2, minlen=3):
    m = m.copy(); N = len(m)
    for s, n in runs(~m, loop):
        if n <= gap and (loop or (s > 0 and s+n < N)): m[[(s+k) % N for k in range(n)]] = True
    for s, n in runs(m, loop):
        if n < minlen: m[[(s+k) % N for k in range(n)]] = False
    return m

class Traj:
    """root trajectory removed from the in-place clip: world = yaw(w t) @ clip + v t"""
    def __init__(self, v=(0, 0, 0), w=0.0):
        self.v = np.array(v, float); self.w = w
    def world(self, p, k):
        return yaw(self.w*k/FPS) @ p + self.v*k/FPS
    def clip(self, p, k):
        return yaw(self.w*k/FPS).T @ (p - self.v*k/FPS)

def solve_feet(D, pelvis, contacts, loop, traj, lock=True, override=None, widen=0.0):
    """Lock planted feet (in the world of `traj`), keep soles above ground, two-bone IK."""
    F = len(D); P = rig.fk(D, pelvis); targets = {}
    for sd, _, sgn in SIDES:
        fi = I[f'foot_{sd}']; bi = I[f'ball_{sd}']
        ankle = P[:, fi] + [sgn*widen, 0, 0]; Rf = D[:, fi]; pts = sole(sd)
        con = contacts[sd]
        # planted: flatten roll/yaw noise, preserve heel-toe pitch
        low = np.min(np.einsum('fij,kj->fki', Rf, pts)[:, :, 1], axis=1)
        ball_rel = Rf @ pts[1]
        corr = np.zeros((F, 3)); have = np.zeros(F, bool)
        if lock:
            for s0, n in runs(con, loop):
                ks = np.arange(s0, s0+n); idx = ks % F
                W = np.array([traj.world(ankle[i] + ball_rel[i], k) for k, i in zip(ks, idx)])
                anchor = W.mean(0)
                for k, i in zip(ks, idx):
                    c = traj.clip(anchor, k)
                    corr[i] = [c[0]-ankle[i, 0]-ball_rel[i, 0], -low[i]-ankle[i, 1], c[2]-ankle[i, 2]-ball_rel[i, 2]]
                    have[i] = True
        if have.any():
            # interpolate the correction across swing phases
            known = np.where(have)[0]
            for i in np.where(~have)[0]:
                prev = known[known < i]; nxt = known[known > i]
                if loop:
                    p0 = prev[-1] if len(prev) else known[-1]-F; n0 = nxt[0] if len(nxt) else known[0]+F
                else:
                    p0 = prev[-1] if len(prev) else None; n0 = nxt[0] if len(nxt) else None
                if p0 is None: corr[i] = corr[n0 % F]
                elif n0 is None: corr[i] = corr[p0 % F]
                else:
                    u = (i-p0)/(n0-p0); u = u*u*(3-2*u)
                    corr[i] = corr[p0 % F]*(1-u) + corr[n0 % F]*u
        T = ankle + corr
        T[:, 1] = np.maximum(T[:, 1], -low)
        targets[sd] = T if override is None else override[sd]
    # keep the two ankles apart
    d = targets['l'] - targets['r']
    lat = D[:, I['pelvis']] @ np.array([1.0, 0, 0])
    dist = np.linalg.norm(d*[1, 0.6, 1], axis=1)
    for i in np.where(dist < 0.15)[0]:
        if not (contacts['l'][i] and contacts['r'][i]):
            sd, sg = ('r', -1) if contacts['l'][i] else ('l', 1)
            targets[sd][i] += sg*lat[i]*(0.15-dist[i])
    # pelvis drop so that neither leg has to over-extend (soft knee)
    maxd = LEG*0.992
    drop = np.zeros(F)
    for sd, _, _ in SIDES:
        h = rig.fk(D, pelvis)[:, I[f'thigh_{sd}']]
        v = targets[sd] - h
        horiz = np.minimum(np.linalg.norm(v[:, [0, 2]], axis=1), maxd*0.95)
        need = -v[:, 1] - np.sqrt(maxd**2 - horiz**2)
        drop = np.maximum(drop, need)
    ds = smooth(maximum_filter1d(drop, 5, mode='wrap' if loop else 'nearest'), 2.0, loop)
    drop = np.maximum(ds, drop)
    pelvis = pelvis - drop[:, None]*[0, 1, 0]
    D = D.copy(); P = rig.fk(D, pelvis)
    for sd, _, _ in SIDES:
        ti, ci, fi = I[f'thigh_{sd}'], I[f'calf_{sd}'], I[f'foot_{sd}']
        H, K, A = P[:, ti], P[:, ci], P[:, fi]
        l1 = np.linalg.norm(rig.head[ci]-rig.head[ti]); l2 = np.linalg.norm(rig.head[fi]-rig.head[ci])
        v = targets[sd]-H; d = np.clip(np.linalg.norm(v, axis=1), abs(l1-l2)+0.02, maxd+0.004); u = norm(v)
        # knee direction: the captured bend plane, biased forward when nearly straight
        fwd = D[:, ti] @ np.array([0, 0, 1.0])
        bend = (K-H) - norm(A-H)*((K-H)*norm(A-H)).sum(1, keepdims=True) + fwd*0.03
        bend = norm(bend - u*(bend*u).sum(1, keepdims=True))
        ca = (l1*l1+d*d-l2*l2)/(2*l1*d); sa = np.sqrt(np.clip(1-ca*ca, 0, 1))
        K2 = H + l1*(u*ca[:, None] + bend*sa[:, None]); A2 = H + u*d[:, None]
        D[:, ti] = between(K-H, K2-H) @ D[:, ti]
        calf_dir = between(K-H, K2-H) @ (A-K)[:, :, None]
        D[:, ci] = between(calf_dir[:, :, 0], A2-K2) @ between(K-H, K2-H) @ D[:, ci]
    return D, pelvis

def detect_contacts(r, loop, hmax=0.075, vmax=0.45):
    """from the source capture, in its own world"""
    out = {}
    for sd, _, _ in SIDES:
        m = np.zeros(r['F'], bool)
        for key in ('toe_', 'ankle_'):
            p = r['src'][key+sd]
            v = np.linalg.norm(np.gradient(p[:, [0, 2]], axis=0), axis=1)*FPS
            rest = max(np.percentile(p[:, 1], 8), 0.0)
            m |= (p[:, 1] < min(rest, 0.16)+hmax) & (smooth(v, 0.7, False) < vmax)
        out[sd] = m
    return out

# ---------------------------------------------------------------- arms
def clear_arms(D, pelvis, loop, abduct=0.0):
    """keep elbows/wrists/hands outside torso and thigh capsules (clothes + gear margin)"""
    D = D.copy()
    for sd, _, sgn in SIDES:
        arm = [I[n] for n in rig.names if n.endswith('_'+sd) and n.split('_')[0] in ('upperarm', 'lowerarm', 'hand', 'thumb', 'index', 'middle', 'ring', 'pinky')]
        total = np.full(len(D), np.radians(abduct))
        fwd = D[:, I['spine_02']] @ np.array([0, 0, 1.0])
        def apply(D0, ang):
            Q = axis_angle(fwd, ang*sgn)
            D1 = D0.copy(); D1[:, arm] = Q[:, None] @ D0[:, arm]; return D1
        def penetration(D1):
            P = rig.fk(D1, pelvis)
            sh, el, wr = P[:, I[f'upperarm_{sd}']], P[:, I[f'lowerarm_{sd}']], P[:, I[f'hand_{sd}']]
            tip = P[:, I[f'middle_01_{sd}']]
            pts = [(el, 0.05), ((el+wr)/2, 0.045), (wr, 0.035), (tip, 0.03)]
            caps = [(P[:, I['pelvis']]-[0, 0.03, 0], P[:, I['spine_03']], 0.145), (P[:, I['spine_03']], P[:, I['neck_01']]-[0, 0.08, 0], 0.15),
                    (P[:, I[f'thigh_{sd}']], P[:, I[f'calf_{sd}']], 0.085)]
            worst = np.zeros(len(D1))
            for p, rp in pts:
                for a, b, rc in caps:
                    ab = b-a; t = np.clip(((p-a)*ab).sum(1)/(ab*ab).sum(1), 0, 1)
                    worst = np.maximum(worst, rc+rp - np.linalg.norm(p-a-ab*t[:, None], axis=1))
            return worst
        for it in range(14):
            pen = penetration(apply(D, total))
            total = total + np.where(pen > 0.004, np.radians(2.5), 0)
        extra = total - np.radians(abduct)
        total = np.radians(abduct) + np.maximum(smooth(maximum_filter1d(extra, 5, mode='wrap' if loop else 'nearest'), 2.0, loop), extra*0.8)
        D = apply(D, total)
    return D

def relax_fingers(D, amount=1.0):
    """natural half-curl, increasing from index to little finger"""
    L = to_local(D)
    angles = {'index': (12, 22, 14), 'middle': (18, 28, 18), 'ring': (22, 32, 20), 'pinky': (24, 34, 22), 'thumb': (4, 10, 14)}
    for sd, _, _ in SIDES:
        n = palm_normal(sd); acc = {}
        for f, a in angles.items():
            for k in range(3):
                j = I[f'{f}_0{k+1}_{sd}']
                d = norm(rig.tail[j]-rig.head[j])
                L[:, j] = axis_angle(np.cross(d, n), np.radians(a[k]*amount))
    return to_world(L)

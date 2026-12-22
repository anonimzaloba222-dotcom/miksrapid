"""Minimal BVH reader + forward kinematics (CMU cgspeed conversion, Y up, faces +Z at rest)."""
import numpy as np

def euler(axis, deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a)
    m = np.zeros((len(a), 3, 3))
    i = 'XYZ'.index(axis); j, k = (i+1) % 3, (i+2) % 3
    m[:, i, i] = 1; m[:, j, j] = c; m[:, k, k] = c; m[:, j, k] = -s; m[:, k, j] = s
    return m

def load(path, fps=30):
    tok = open(path).read().split()
    names, parent, off, chans = [], [], [], []
    stack, i, end = [], 0, False
    while tok[i] != 'MOTION':
        t = tok[i]
        if t in ('ROOT', 'JOINT'):
            names.append(tok[i+1]); parent.append(stack[-1] if stack else -1); off.append(None); chans.append([]); cur = len(names)-1; i += 2
        elif t == 'End':
            names.append(names[cur]+'_End'); parent.append(cur); off.append(None); chans.append([]); cur = len(names)-1; i += 2
        elif t == '{': stack.append(cur); i += 1
        elif t == '}': stack.pop(); cur = stack[-1] if stack else 0; i += 1
        elif t == 'OFFSET': off[cur] = [float(v) for v in tok[i+1:i+4]]; i += 4
        elif t == 'CHANNELS':
            n = int(tok[i+1]); chans[cur] = tok[i+2:i+2+n]; i += 2+n
        else: i += 1
    nf = int(tok[i+2]); ft = float(tok[i+5]); data = np.array(tok[i+6:], float).reshape(nf, -1)
    # anti-aliased downsample to fps
    step = (1/ft)/fps
    off = np.array(off)
    R = np.zeros((nf, len(names), 3, 3)); P = np.zeros((nf, len(names), 3)); c = 0
    for j, p in enumerate(parent):
        loc = np.tile(np.eye(3), (nf, 1, 1)); pos = np.tile(off[j], (nf, 1))
        for ch in chans[j]:
            v = data[:, c]; c += 1
            if ch.endswith('position'): pos[:, 'XYZ'.index(ch[0])] = v
            else: loc = loc @ euler(ch[0], v)
        if p < 0: R[:, j] = loc; P[:, j] = pos
        else:
            R[:, j] = R[:, p] @ loc; P[:, j] = P[:, p] + np.einsum('fij,fj->fi', R[:, p], pos)
    # first frame of cgspeed files is a T pose: drop it
    R, P = R[1:], P[1:]
    from scipy.ndimage import gaussian_filter1d
    R = gaussian_filter1d(R, step*0.35, axis=0); P = gaussian_filter1d(P, step*0.35, axis=0)
    t = np.arange(0, len(P)-1, step); i0 = t.astype(int); a = (t-i0)
    R = R[i0]*(1-a)[:, None, None, None] + R[i0+1]*a[:, None, None, None]
    P = P[i0]*(1-a)[:, None, None] + P[i0+1]*a[:, None, None]
    u, _, vt = np.linalg.svd(R); R = u @ vt
    return dict(names=names, parent=parent, offset=off, R=R, P=P)

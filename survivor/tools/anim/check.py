"""Numerical checks and stick/capsule contact sheets."""
import numpy as np
from PIL import Image, ImageDraw
from retarget import *

def metrics(c):
    D, pel, traj, loop = c['D'], c['pelvis'], c['traj'], c['loop']
    F = len(D); P = rig.fk(D, pel)
    slide = []; pen = 0.0; low = 1e9
    for sd in 'lr':
        fi = I['foot_'+sd]; pts = sole(sd)
        sw = P[:, fi, None] + np.einsum('fij,kj->fki', D[:, fi], pts)
        low = min(low, sw[:, :, 1].min())
        ball = sw[:, 1]; con = c['contacts'][sd]
        for s, n in runs(con, loop):
            for k in range(s, s+n-1):
                a, b = traj.world(ball[k % F], k), traj.world(ball[(k+1) % F], k+1)
                slide.append(np.linalg.norm((b-a)[[0, 2]]))
    # knee flexion angle and its per-frame change
    knee = []
    for sd in 'lr':
        u = norm(P[:, I['calf_'+sd]]-P[:, I['thigh_'+sd]]); v = norm(P[:, I['foot_'+sd]]-P[:, I['calf_'+sd]])
        knee.append(np.degrees(np.arccos(np.clip((u*v).sum(1), -1, 1))))
    knee = np.array(knee)
    dk = np.diff(knee, axis=1, append=knee[:, :1] if loop else knee[:, -1:])
    ddk = np.abs(dk - np.roll(dk, 1, 1))[:, 0 if loop else 1:(None if loop else -1)].max()
    # seam: joint speed across the wrap relative to the clip's own distribution
    seam = None
    if loop:
        Q = P - pel[:, None]*[0, 0, 0]
        step = np.linalg.norm(np.diff(np.concatenate([Q, Q[:1]]), axis=0), axis=2).mean(1)
        vel = np.diff(np.concatenate([Q, Q[:2]]), axis=0)[:F+1]
        acc = np.linalg.norm(np.diff(vel, axis=0), axis=2).max(1)*1000   # mm/frame^2, last two entries span the wrap
        seam = (float(acc[-2:].max()), float(np.median(acc)), float(acc.max()))
    ank = np.linalg.norm(P[:, I['foot_l']]-P[:, I['foot_r']], axis=1).min()
    # hand to torso-axis clearance
    clear = 1e9
    for sd in 'lr':
        for n in ('hand_', 'lowerarm_'):
            p = P[:, I[n+sd]]; a = P[:, I['pelvis']]; b = P[:, I['neck_01']]
            t = np.clip(((p-a)*(b-a)).sum(1)/((b-a)**2).sum(1), 0, 1)
            clear = min(clear, np.linalg.norm(p-a-(b-a)*t[:, None], axis=1).min())
    return dict(slide_mean=float(np.mean(slide)*1000) if slide else 0.0, slide_max=float(np.max(slide)*1000) if slide else 0.0,
                sole_min=float(low*1000), knee_min=float(knee.min()), knee_accel=float(ddk), ankle_sep=float(ank*100),
                arm_clear=float(clear*100), seam=seam)

WIDTH = {'thigh': 15, 'calf': 11, 'foot': 8, 'ball': 7, 'upperarm': 10, 'lowerarm': 8, 'hand': 6, 'clavicle': 9,
         'pelvis': 24, 'spine': 30, 'neck': 10, 'head': 22, 'thumb': 2, 'index': 2, 'middle': 2, 'ring': 2, 'pinky': 2}

def draw(d, P, D, cx, base, sc, view, con):
    def pr(p):
        if view == 'front': return (cx - (-p[0])*sc, base - p[1]*sc), p[2]
        return (cx + p[2]*sc, base - p[1]*sc), -p[0] if False else p[0]
    segs = []
    for j, n in enumerate(rig.names):
        k = n.split('_')[0]
        if k not in WIDTH: continue
        kids = [q for q, p in enumerate(rig.parent) if p == j and rig.names[q].split('_')[0] in WIDTH]
        end = P[j] + D[j] @ (rig.tail[j]-rig.head[j])
        a, za = pr(P[j]); b, zb = pr(end)
        col = (200, 70, 60) if n.endswith('_l') else (60, 80, 200) if n.endswith('_r') else (110, 110, 110)
        depth = (za+zb)/2 if view == 'front' else -(za+zb)/2 if False else (za+zb)/2
        segs.append((depth, a, b, max(1, int(WIDTH[k]*sc/190)), col, n))
    for _, a, b, w, col, n in sorted(segs, key=lambda s: s[0]):
        d.line([a, b], fill=col, width=w)
        for q in (a, b): d.ellipse([q[0]-w/2, q[1]-w/2, q[0]+w/2, q[1]+w/2], fill=col)
    # nose marker shows facing
    hd = P[I['head']] + D[I['head']] @ np.array([0, 0.06, 0.0]); nz = hd + D[I['head']] @ np.array([0, 0, 0.15])
    d.line([pr(hd)[0], pr(nz)[0]], fill=(0, 0, 0), width=2)
    for k, sd in enumerate('lr'):
        if con[sd]: d.rectangle([cx-14+k*18, base+4, cx-4+k*18, base+9], fill=(200, 70, 60) if sd == 'l' else (60, 80, 200))

def sheet(name, c, path, n=12):
    D, pel = c['D'], c['pelvis']; F = len(D); P = rig.fk(D, pel)
    W, H, sc = 150, 330, 155
    im = Image.new('RGB', (W*n, H*2), 'white'); d = ImageDraw.Draw(im)
    for r, view in enumerate(('front', 'side')):
        base = H*(r+1)-25
        d.line([0, base, W*n, base], fill=(180, 180, 180))
        for k in range(n):
            f = int(k*F/n) if c['loop'] else int(round(k*(F-1)/(n-1)))
            draw(d, P[f], D[f], W*k+W//2, base, sc, view, {s: c['contacts'][s][f] for s in 'lr'})
            d.text((W*k+4, H*r+3), f'{name} {view} {f/FPS:.2f}s', fill=(0, 0, 0))
    im.save(path)

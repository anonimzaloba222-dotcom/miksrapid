"""One builder per clip. Each returns dict(D, pelvis, loop, traj, contacts, take[, event])."""
import numpy as np
from retarget import *

def inplace(D, pelvis, fy_keep=True):
    N = len(pelvis)
    base = rig.h('pelvis')
    xz = pelvis[:, [0, 2]]
    pelvis = pelvis.copy(); pelvis[:, [0, 2]] = xz - xz.mean(0) + base[[0, 2]]
    return pelvis

def calibrate(D, pelvis, contacts):
    """shift the whole body so planted soles sit on y=0"""
    P = rig.fk(D, pelvis); res = []
    for sd, _, _ in SIDES:
        low = np.einsum('fij,kj->fki', D[:, rig.i['foot_'+sd]], sole(sd))[:, :, 1].min(1)
        res += list((-low - P[:, rig.i['foot_'+sd], 1])[contacts[sd]])
    return pelvis + np.array([0, np.median(res), 0])

def finish(D, pelvis, contacts, loop, traj, take_, abduct=3.0, fingers=1.0, widen=0.0, **kw):
    D = relax_fingers(D, fingers)
    D = clear_arms(D, pelvis, loop, abduct)
    D, pelvis = solve_feet(D, pelvis, contacts, loop, traj, widen=widen)
    return dict(D=D, pelvis=pelvis, contacts=contacts, loop=loop, traj=traj, take=take_, **kw)

def gait(name, t0, t1, dmin, dmax, axis, hmax=0.075, vmax=None, **kw):
    """axis: (x,z) unit travel direction in character space"""
    i, j = find_cycle(name, t0, t1, dmin, dmax)
    r0 = retarget(name)
    ab = r0['fy']+r0['face']
    face = np.arctan2(np.sin(ab[i:j]).mean(), np.cos(ab[i:j]).mean())
    N = j-i; T = N/FPS
    end = min(j+min(8, N//3), len(r0['fy']))
    r = retarget(name, i, max(end, j+1), face)
    travel = r['pelvis'][N]-r['pelvis'][0]
    ax = np.array([axis[0], 0, axis[1]])
    speed = float(travel @ ax / T)
    v = ax*speed
    cont = detect_contacts(r, True, hmax, vmax or max(0.5, 0.4*speed))
    cont = {k: clean_mask(m[:N], True) for k, m in cont.items()}
    pelvis = r['pelvis'] - np.arange(r['F'])[:, None]/N*(travel*[1, 0, 1])
    L, pelvis = crossfade_loop(to_local(r['D']), pelvis, N)
    D = to_world(L)
    pelvis = inplace(D, pelvis)
    pelvis = calibrate(D, pelvis, cont)
    return finish(D, pelvis, cont, True, Traj(v), f'{name} frames {i}-{j} ({i/FPS:.2f}-{j/FPS:.2f}s)', speed=speed, **kw)

def turn(name, t0, t1, dmin, dmax):
    i, j = find_cycle(name, t0, t1, dmin, dmax)
    q = retarget(name)
    N = j-i
    r = retarget(name, i, max(min(j+10, q['F']), j+1), q['fy'][i]+q['face'])
    F = r['F']
    total = r['fy'][N]-r['fy'][0]
    w = total/(N/FPS)
    cont = detect_contacts(r, True, 0.06, 0.3)
    cont = {k: clean_mask(m[:N], True) for k, m in cont.items()}
    base = r['pelvis'][:, [0, 2]]
    drift = base[0] + np.arange(F)[:, None]/N*(base[N]-base[0])
    pelvis = r['pelvis'].copy(); pelvis[:, [0, 2]] = base - drift
    Q = yaw(-(r['fy'][0] + w*np.arange(F)/FPS))
    D = Q[:, None] @ r['D']
    D[:, I['Root']] = np.eye(3)     # Root is never animated
    pelvis = np.einsum('fij,fj->fi', Q, pelvis)
    L, pelvis = crossfade_loop(to_local(D), pelvis, N)
    for n in ('neck_01', 'head'):   # the subject tilts the head to watch the floor: damp it
        L[:, I[n]] = blend_rot(np.eye(3), L[:, I[n]], 0.45)
    D = to_world(L)
    pelvis = inplace(D, pelvis)
    pelvis = calibrate(D, pelvis, cont)
    return finish(D, pelvis, cont, True, Traj(w=w), f'{name} frames {i}-{j}', speed=0.0, yawRate=float(w), abduct=4.0, widen=0.04)

def standing(name, t0, t1, dmin, dmax):
    i, j = find_cycle(name, t0, t1, dmin, dmax)
    q = retarget(name)
    face = q['fy'][i:j].mean()+q['face']
    r = retarget(name, i, min(j+40, q['F']), face)
    L, pelvis = crossfade_loop(to_local(r['D']), r['pelvis'], j-i)
    D = to_world(L)
    pelvis = inplace(D, pelvis)
    cont = {s: np.ones(j-i, bool) for s in 'lr'}
    pelvis = calibrate(D, pelvis, cont)
    return D, pelvis, cont, f'{name} frames {i}-{j}'

def level_head(D, pitch_deg, roll_keep=0.35):
    """bring the average gaze to pitch_deg (negative = down) and tame sideways head tilt, keeping the motion"""
    D = D.copy()
    f = D[:, I['head']] @ np.array([0, 0, 1.0])
    err = np.radians(pitch_deg) - np.arcsin(np.clip(f[:, 1], -1, 1)).mean()
    lat = D[:, I['spine_03']] @ np.array([1.0, 0, 0])
    L = to_local(D)
    for n, k in (('neck_01', 0.55), ('head', 0.45)):
        W = to_world(L)
        ax = W[:, rig.parent[I[n]]].swapaxes(1, 2) @ lat[:, :, None]
        L[:, I[n]] = axis_angle(ax[:, :, 0], np.full(len(D), -err*k)) @ L[:, I[n]]
    D = to_world(L)
    hd = D[:, I['head']]; fw = norm(hd @ np.array([0, 0, 1.0]))
    flat = frame(fw, np.array([0, 1.0, 0])) @ frame(np.array([0, 0, 1.0]), np.array([0, 1.0, 0])).T
    D[:, I['head']] = blend_rot(flat, hd, roll_keep)
    for b in ('eye_l', 'eye_r', 'jaw'):
        D[:, I[b]] = D[:, I['head']]
    return D

def breathe(D, amp, cycles):
    """subtle chest rise, whole number of cycles per loop"""
    N = len(D); ph = np.sin(2*np.pi*cycles*np.arange(N)/N)
    L = to_local(D)
    for n, k in (('spine_02', -1.0), ('spine_03', -0.8), ('neck_01', 1.2), ('clavicle_l', 0), ('clavicle_r', 0)):
        if k: L[:, I[n]] = axis_angle([1, 0, 0], np.radians(k*amp)*ph) @ L[:, I[n]]
    for n, sg in (('clavicle_l', 1), ('clavicle_r', -1)):
        L[:, I[n]] = axis_angle([0, 0, 1], sg*np.radians(0.8*amp)*ph) @ L[:, I[n]]
    return to_world(L)

def idle():
    D, pelvis, cont, tk = standing('77_02', 0.1, 7.7, 4.5, 6.0)
    D = level_head(D, -6)
    D = breathe(D, 0.9, max(1, round(len(D)/FPS/3.6)))
    return finish(D, pelvis, cont, True, Traj(), tk+' + added breathing', abduct=5.0, speed=0.0)

def idle_alert():
    D, pelvis, cont, tk = standing('77_02', 0.1, 7.0, 3.5, 4.6)
    N = len(D)
    # upper body look-around layered from take 77_04
    r = retarget('77_04', 30, 30+N+20)
    Lr = to_local(r['D'])
    hy = r['fy']-r['fy'].mean()
    hy = np.clip(smooth(hy, 4, False)*0.6, -0.5, 0.5)
    def loopify(x):
        """cross-fade the 20 spare frames into the start"""
        w = np.linspace(0, 1, 20); y = x[:N].copy()
        if x.ndim == 1: y[:20] = x[N:N+20]*(1-w) + x[:20]*w
        else: y[:20] = blend_rot(x[N:N+20], x[:20], w)
        return y
    hy = loopify(hy)
    L = to_local(D)
    for n in ('spine_01', 'spine_02', 'spine_03', 'neck_01', 'head'):
        src = loopify(Lr[:, I[n]])
        L[:, I[n]] = blend_rot(L[:, I[n]], src, 0.4)
    for n, k in (('spine_01', .1), ('spine_02', .15), ('spine_03', .15), ('neck_01', .35), ('head', .35)):
        L[:, I[n]] = yaw(hy*k) @ L[:, I[n]]
    # guarded posture: slight crouch and forward lean
    L[:, I['spine_01']] = axis_angle([1, 0, 0], np.radians(2)) @ L[:, I['spine_01']]
    L[:, I['neck_01']] = axis_angle([1, 0, 0], np.radians(-3)) @ L[:, I['neck_01']]
    for sd in 'lr':
        L[:, I['lowerarm_'+sd]] = L[:, I['lowerarm_'+sd]] @ axis_angle(np.cross(rig.h('hand_'+sd)-rig.h('lowerarm_'+sd), [0, 0, 1]), np.radians(14))
    D = to_world(L)
    pelvis = pelvis - [0, 0.025, 0]
    D = level_head(D, -4)
    D = breathe(D, 1.3, max(1, round(N/FPS/2.6)))
    return finish(D, pelvis, cont, True, Traj(), tk+' legs; torso/head from 77_04 frames 30+', abduct=6.0, fingers=1.4, speed=0.0)

def crouch_idle(cw):
    N = 120
    L = to_local(cw['D'])
    pose = L[0].copy()
    for j in range(len(rig.names)):
        pose[j] = q2m(np.linalg.eigh(np.einsum('fi,fj->ij', m2q(L[:, j]), m2q(L[:, j])))[1][:, -1])
    L = np.repeat(pose[None], N, 0)
    ph = 2*np.pi*np.arange(N)/N
    L[:, I['head']] = yaw(np.radians(9)*np.sin(ph)) @ L[:, I['head']]
    L[:, I['neck_01']] = yaw(np.radians(6)*np.sin(ph)) @ L[:, I['neck_01']]
    # level the pelvis heading
    L[:, I['pelvis']] = yaw(0) @ L[:, I['pelvis']]
    D = to_world(L)
    y = cw['pelvis'][:, 1].mean()-0.07
    pelvis = np.stack([0.006*np.sin(ph), y+0.004*np.sin(2*ph), np.full(N, rig.h('pelvis')[2]-0.02)], 1)
    over = {}
    for sd, _, sg in SIDES:
        a = rig.h('foot_'+sd)
        heel = sd == 'r'
        Rf = yaw(sg*0.18) @ axis_angle([1, 0, 0], np.radians(28 if heel else 0))
        fi = I['foot_'+sd]; D[:, fi] = Rf; D[:, I['ball_'+sd]] = yaw(sg*0.18)
        low = (sole(sd) @ Rf.T)[:, 1].min()
        over[sd] = np.tile([sg*0.19, -low, a[2] + (0.17 if sd == 'l' else -0.22)], (N, 1))
    D = breathe(D, 1.0, 1)
    D = relax_fingers(D, 1.2)
    D = clear_arms(D, pelvis, True, 6.0)
    cont = {s: np.ones(N, bool) for s in 'lr'}
    D, pelvis = solve_feet(D, pelvis, cont, True, Traj(), lock=False, override=over)
    return dict(D=D, pelvis=pelvis, contacts=cont, loop=True, traj=Traj(), speed=0.0,
                take='keyed: mean upper-body pose of crouch_walk (136_09), IK-placed staggered feet')

# ------------------------------------------------------------- jumps
def jump_parts():
    r = retarget('16_01')
    toe = np.minimum(r['src']['toe_l'][:, 1], r['src']['toe_r'][:, 1])
    air = runs(toe > toe[:15].mean()+0.07, False)
    s, n = max(air, key=lambda x: x[1])
    return r, s, s+n

def jump(kind):
    r, to, td = jump_parts()
    N = r['F']
    D = r['D']; pelvis = r['pelvis'].copy()
    stand = np.median(pelvis[:12, 1])
    lift = np.maximum(pelvis[:, 1]-stand-0.03, 0)   # the engine moves the capsule, keep the clip grounded
    pelvis[:, 1] -= lift
    cont = detect_contacts(r, False, 0.05, 0.6)
    for k in cont:
        cont[k][to:td] = False; cont[k][:max(to-8, 0)] = True; cont[k][td+5:] = True
    if kind == 'jump_start':
        a, b = max(to-16, 0), to+3
    elif kind == 'jump_land':
        a, b = td-2, min(td+34, N)
    if kind == 'jump_air':
        apex = (to+td)//2; n = 36
        ph = 2*np.pi*np.arange(n)/n
        k = apex + 1.6*np.sin(ph)
        i0 = k.astype(int)
        D2 = blend_rot(D[i0], D[i0+1], (k-i0)[:, None]*np.ones((1, len(rig.names))))
        p = np.tile(pelvis[apex], (n, 1)); p[:, [0, 2]] = rig.h('pelvis')[[0, 2]]
        cont = {s: np.zeros(n, bool) for s in 'lr'}
        return finish(D2, p, cont, True, Traj(), f'16_01 apex frame {apex} (held, small oscillation)', abduct=5.0, speed=0.0)
    pelvis[:, [0, 2]] = pelvis[:, [0, 2]] - pelvis[a:b, [0, 2]].mean(0) + rig.h('pelvis')[[0, 2]]
    c = {k: v[a:b] for k, v in cont.items()}
    D, pelvis = D[a:b], pelvis[a:b]
    pelvis = calibrate(D, pelvis, c)
    return finish(D, pelvis, c, False, Traj(), f'16_01 frames {a}-{b} (takeoff {to}, touchdown {td})', abduct=5.0, speed=0.0)

# ------------------------------------------------------------- interactions
def blend_to_idle(D, pelvis, idl, nin=9, nout=12):
    L = to_local(D); Li = to_local(idl['D'][:1])[0]
    F = len(D); w = np.ones(F)
    u = np.linspace(0, 1, nin); w[:nin] = u*u*(3-2*u)
    u = np.linspace(1, 0, nout); w[-nout:] = u*u*(3-2*u)
    out = blend_rot(np.broadcast_to(Li, L.shape), L, np.broadcast_to(w[:, None], L.shape[:2]))
    pelvis = idl['pelvis'][0]*(1-w[:, None]) + pelvis*w[:, None]
    return to_world(out), pelvis

def pickup(idl):
    r0 = retarget('115_06')
    r = retarget('115_06', 0, None, r0['fy'][:10].mean()+r0['face'])
    D, pelvis = r['D'], r['pelvis'].copy()
    pelvis[:, [0, 2]] = pelvis[:, [0, 2]] - pelvis[0, [0, 2]] + rig.h('pelvis')[[0, 2]]
    cont = {s: np.ones(len(D), bool) for s in 'lr'}
    pelvis = calibrate(D, pelvis, cont)
    D, pelvis = blend_to_idle(D, pelvis, idl)
    c = finish(D, pelvis, cont, False, Traj(), '115_06 (bend knees and pick up), ends blended to idle', abduct=4.0, fingers=0.9, speed=0.0)
    P = rig.fk(c['D'], c['pelvis'])
    h = P[:, I['hand_r'], 1] + P[:, I['hand_l'], 1]
    c['event'] = float(np.argmin(h))/FPS
    return c

def arm_ik(D, pelvis, sd, target, pole, along, palm, w):
    """place wrist at target (F,3); w (F,) blends from the incoming pose"""
    ui, li, hi = I['upperarm_'+sd], I['lowerarm_'+sd], I['hand_'+sd]
    P = rig.fk(D, pelvis); F = len(D)
    S, E, W = P[:, ui], P[:, li], P[:, hi]
    l1 = np.linalg.norm(rig.head[li]-rig.head[ui]); l2 = np.linalg.norm(rig.head[hi]-rig.head[li])
    T = W*(1-w[:, None]) + target*w[:, None]
    v = T-S; d = np.clip(np.linalg.norm(v, axis=1), 0.12, (l1+l2)*0.985); u = norm(v)
    bend = norm((E-S)*(1-w[:, None]) + np.asarray(pole, float)*w[:, None])
    bend = norm(bend - u*(bend*u).sum(1, keepdims=True))
    ca = (l1*l1+d*d-l2*l2)/(2*l1*d); sa = np.sqrt(np.clip(1-ca*ca, 0, 1))
    E2 = S + l1*(u*ca[:, None]+bend*sa[:, None]); W2 = S+u*d[:, None]
    fingers = [I[n] for n in rig.names if n.endswith('_'+sd) and n.split('_')[0] in ('thumb', 'index', 'middle', 'ring', 'pinky')]
    Du = between(E-S, E2-S) @ D[:, ui]
    pre = between(E-S, E2-S) @ D[:, li]
    Dl = between((between(E-S, E2-S) @ (W-E)[:, :, None])[:, :, 0], W2-E2) @ pre
    along_r = norm(rig.h('middle_01_'+sd)-rig.h('hand_'+sd)); n_r = palm_normal(sd)
    Dh_t = frame(along, palm) @ frame(along_r, n_r).T
    Dh = blend_rot(Dl @ D[:, li].swapaxes(1, 2) @ D[:, hi], np.broadcast_to(Dh_t, (F, 3, 3)), w)
    # share the wrist twist with the forearm
    ax = norm(W2-E2)
    a = (Dl @ n_r); b = (Dh @ n_r)
    a = a-ax*(a*ax).sum(1, keepdims=True); b = b-ax*(b*ax).sum(1, keepdims=True)
    ang = np.arctan2((np.cross(a, b)*ax).sum(1), (a*b).sum(1))
    Dl = axis_angle(ax, ang*0.55) @ Dl
    D = D.copy(); local_f = {f: D[:, hi].swapaxes(1, 2) @ D[:, f] for f in fingers}
    D[:, ui], D[:, li], D[:, hi] = Du, Dl, Dh
    for f in fingers: D[:, f] = Dh @ local_f[f]
    return D

def keys(F, pts):
    """smooth interpolation of (time, value) keys"""
    from scipy.interpolate import PchipInterpolator
    t = np.arange(F)/FPS
    k = np.array([p[0] for p in pts]); v = np.array([p[1] for p in pts], float)
    return PchipInterpolator(k, v, axis=0)(np.clip(t, k[0], k[-1]))

def base_from_idle(idl, F):
    n = len(idl['D']); idx = np.arange(F) % n
    return idl['D'][idx].copy(), idl['pelvis'][idx].copy()

def additive(D, spec):
    L = to_local(D)
    for bone, axis, ang in spec:
        L[:, I[bone]] = axis_angle(axis, np.radians(ang)) @ L[:, I[bone]]
    return to_world(L)

def inspect(idl):
    F = int(4.2*FPS)+1
    D, pelvis = base_from_idle(idl, F)
    env = keys(F, [(0, 0), (0.9, 1), (3.2, 1), (4.2, 0)])
    D = additive(D, [('spine_02', [1, 0, 0], env*3), ('neck_01', [1, 0, 0], env*11), ('head', [1, 0, 0], env*16),
                     ('head', [0, 1, 0], keys(F, [(0, 0), (1.1, -6), (1.9, 5), (2.7, -3), (4.2, 0)]))])
    turnk = keys(F, [(0, 0), (1.1, 0), (1.7, 1), (2.4, -0.5), (3.0, 0), (4.2, 0)])
    one = np.ones(F)
    tr = np.stack([-0.085 - 0.02*turnk, 1.21 + 0.025*turnk, 0.30 + 0.0*one], 1)
    tl = np.stack([0.095*one, 1.175 - 0.01*turnk, 0.29*one], 1)
    w = keys(F, [(0, 0), (0.95, 1), (3.2, 1), (4.1, 0), (4.2, 0)])
    palm_r = norm(np.stack([0.8 - 0.5*turnk, 0.55 + 0.4*np.abs(turnk), -0.1*one], 1))
    D = arm_ik(D, pelvis, 'r', tr, [-0.7, -0.6, -0.25], np.tile(norm(np.array([0.45, 0.2, 0.85])), (F, 1)), palm_r, w)
    D = arm_ik(D, pelvis, 'l', tl, [0.7, -0.6, -0.25], np.tile(norm(np.array([-0.55, 0.2, 0.8])), (F, 1)),
               np.tile(norm(np.array([-0.55, 0.8, -0.1])), (F, 1)), w)
    cont = {s: np.ones(F, bool) for s in 'lr'}
    D, pelvis = solve_feet(D, pelvis, cont, False, Traj())
    return dict(D=D, pelvis=pelvis, contacts=cont, loop=False, traj=Traj(), speed=0.0, event=1.0,
                take='keyed on idle base (no suitable capture)')

def open_door(idl):
    F = int(2.4*FPS)+1
    D, pelvis = base_from_idle(idl, F)
    lean = keys(F, [(0, 0), (0.5, 0.3), (0.9, 0.7), (1.45, 1), (2.4, 0)])
    D = additive(D, [('spine_01', [1, 0, 0], lean*5), ('spine_02', [1, 0, 0], lean*4), ('neck_01', [1, 0, 0], -lean*3),
                     ('head', [1, 0, 0], keys(F, [(0, 0), (0.55, 14), (0.95, 9), (1.5, -2), (2.4, 0)])),
                     ('spine_03', [0, 1, 0], keys(F, [(0, 0), (0.9, 7), (1.5, -4), (2.4, 0)]))])
    pelvis = pelvis + lean[:, None]*[0, -0.015, 0.07]
    ik = keys(F, [(0, [-0.3, 0.95, 0.12]), (0.45, [-0.26, 1.0, 0.38]), (0.9, [-0.16, 1.02, 0.52]), (1.1, [-0.165, 0.99, 0.53]),
                  (1.55, [-0.14, 1.02, 0.63]), (2.4, [-0.3, 0.95, 0.12])])
    w = keys(F, [(0, 0), (0.75, 1), (1.6, 1), (2.3, 0), (2.4, 0)])
    roll = keys(F, [(0, 0), (0.9, 0), (1.15, 55), (1.5, 40), (2.4, 0)])
    along = np.tile(norm(np.array([0.25, -0.1, 0.96])), (F, 1))
    palm = np.einsum('fij,j->fi', axis_angle(along, np.radians(roll)), norm(np.array([1.0, 0, -0.2])))
    D = arm_ik(D, pelvis, 'r', ik, [-0.8, -0.55, -0.2], along, palm, w)
    D = clear_arms(D, pelvis, False, 0.0)
    cont = {s: np.ones(F, bool) for s in 'lr'}
    D, pelvis = solve_feet(D, pelvis, cont, False, Traj())
    return dict(D=D, pelvis=pelvis, contacts=cont, loop=False, traj=Traj(), speed=0.0, event=0.95,
                take='keyed on idle base (no door capture in CMU)')

def build_all():
    c = {}
    c['idle'] = idle()
    c['idle_alert'] = idle_alert()
    c['walk'] = gait('35_01', 0.1, 2.9, 0.95, 1.35, (0, 1))
    c['walk_back'] = gait('132_13', 10.8, 16.0, 1.0, 1.7, (0, -1))
    c['strafe_l'] = gait('141_33', 4.8, 7.8, 0.7, 2.0, (1, 0), widen=0.07)
    c['strafe_r'] = gait('141_33', 0.9, 4.0, 0.7, 2.0, (-1, 0), widen=0.09)
    c['jog'] = gait('16_35', 0.0, 1.36, 0.6, 0.9, (0, 1), vmax=1.3)
    c['sprint'] = gait('127_08', 0.0, 1.15, 0.55, 0.8, (0, 1), vmax=2.0)
    c['crouch_walk'] = gait('136_09', 3.0, 8.5, 1.0, 2.0, (0, 1))
    c['crouch_idle'] = crouch_idle(c['crouch_walk'])
    for k in ('jump_start', 'jump_air', 'jump_land'): c[k] = jump(k)
    c['turn_l'] = turn('69_16', 1.5, 6.5, 1.0, 2.6)
    c['turn_r'] = turn('69_18', 1.2, 6.5, 1.0, 2.6)
    c['pickup'] = pickup(c['idle'])
    c['open_door'] = open_door(c['idle'])
    c['inspect'] = inspect(c['idle'])
    return c

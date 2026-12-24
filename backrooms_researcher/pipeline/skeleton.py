"""UE5-Mannequin compatible skeleton fitted to the anatomical base body.

All coordinates: metres, Blender space (+X = character's left, -Y = forward, +Z = up).
Joint axes follow Epic's mannequin convention:
  * spine/neck/head : +X up the bone, +Y backward, +Z to character's right
  * left arm        : +X toward child, Z = elbow hinge axis; left leg: +X away from child (up)
  * right side      : axes are the negated mirror image of the left side
"""
import numpy as np, json, os
WORK = os.environ.get('BRR_WORK') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '_work')
H_SCALE = 1.78 / 1.69        # stature of the base mesh -> 1.78 m researcher
SOLE = 0.036                 # boot sole thickness lifts the whole body
norm = lambda a: np.asarray(a, float) / (np.linalg.norm(a) + 1e-12)

def load_body(level=1):
    b = np.load(f'{WORK}/body{level}.npz')
    v0 = b['v'].astype(np.float64) * H_SCALE
    zmin = np.load(f'{WORK}/body2.npz')['v'][:, 2].min() * H_SCALE
    v0[:, 2] += SOLE - zmin
    return v0, b['f'], b['fs'], b['luv']

def frame(x, y_hint):
    """right handed frame: X exact, Y close to y_hint, Z = X x Y"""
    x = norm(x); y = np.asarray(y_hint, float); y = norm(y - x * (x @ y)); z = np.cross(x, y)
    return np.stack([x, y, z], 1)

def mat(p, R):
    M = np.eye(4); M[:3, :3] = R; M[:3, 3] = p; return M

def mirror(M):
    """negated mirror across the YZ plane (Epic right-side convention)"""
    S = np.diag([-1., 1, 1]); out = np.eye(4)
    out[:3, :3] = -(S @ M[:3, :3]); out[:3, 3] = S @ M[:3, 3]; return out

def build():
    up = np.array([0, 0, SOLE])
    P = {}
    # --- axial chain (vertebral column runs behind the body centreline) ---
    ax = dict(pelvis=(0, .012, .950), spine_01=(0, .014, .998), spine_02=(0, .010, 1.072), spine_03=(0, .014, 1.152),
              spine_04=(0, .028, 1.240), spine_05=(0, .044, 1.348), neck_01=(0, .030, 1.500), neck_02=(0, .006, 1.557), head=(0, -.016, 1.612))
    ax = {k: np.array(v) + up for k, v in ax.items()}
    # --- left limb joints (cross-section centroids of the base body, see fit_joints) ---
    L = json.load(open(f'{WORK}/joints_l.json')); L = {k: np.array(v) for k, v in L.items()}
    J = {}; par = {}
    def add(n, p, M): J[n] = M; par[n] = p
    add('root', None, np.eye(4))
    back = np.array([0, 1., 0])
    chain = ['pelvis', 'spine_01', 'spine_02', 'spine_03', 'spine_04', 'spine_05', 'neck_01', 'neck_02', 'head']
    prev = 'root'
    for i, n in enumerate(chain):
        nxt = ax[chain[i + 1]] if i + 1 < len(chain) else ax[n] + [0, 0, .1]
        d = np.array([0, 0, 1.]) if n in ('pelvis', 'head') else nxt - ax[n]
        add(n, prev, mat(ax[n], frame(d, back))); prev = n
    # --- arm ---
    sh, el, wr = L['upperarm'], L['lowerarm'], L['hand']; cl = np.array([.030, .004, 1.452]) + up
    xu, xf = norm(el - sh), norm(wr - el); hinge = -norm(np.cross(xu, xf))
    add('clavicle_l', 'spine_05', mat(cl, frame(sh - cl, back)))
    Ru = np.stack([xu, np.cross(hinge, xu), hinge], 1); add('upperarm_l', 'clavicle_l', mat(sh, Ru))
    Rf = np.stack([xf, np.cross(hinge, xf), hinge], 1); add('lowerarm_l', 'upperarm_l', mat(el, Rf))
    mids = {f: L[f'{f}_01'] for f in ('index', 'middle', 'ring', 'pinky')}
    xh = norm(mids['middle'] - wr); zh = norm(mids['pinky'] - mids['index']); zh = norm(zh - xh * (xh @ zh)); Rh = np.stack([xh, np.cross(zh, xh), zh], 1)
    add('hand_l', 'lowerarm_l', mat(wr, Rh))
    for f in ('index', 'middle', 'pinky', 'ring'):
        p = [L[f'{f}_0{k}'] for k in (1, 2, 3)] + [L[f'{f}_tip']]
        mc = wr + (p[0] - wr) * .28 + Rh[:, 2] * (p[0] - wr) @ Rh[:, 2] * .0
        def fr(d): x = norm(d); z = norm(zh - x * (x @ zh)); return np.stack([x, np.cross(z, x), z], 1)
        add(f'{f}_metacarpal_l', 'hand_l', mat(mc, fr(p[0] - mc))); pr = f'{f}_metacarpal_l'
        for k in range(3): add(f'{f}_0{k+1}_l', pr, mat(p[k], fr(p[k + 1] - p[k]))); pr = f'{f}_0{k+1}_l'
    p = [L[f'thumb_0{k}'] for k in (1, 2, 3)] + [L['thumb_tip']]; pr = 'hand_l'
    # thumb hinge: normal of the plane it flexes in (toward the palm / little finger)
    palm_c = (mids['index'] + mids['pinky']) / 2 + Rh[:, 1] * .02
    for k in range(3):
        x = norm(p[k + 1] - p[k]); y = palm_c - p[k + 1]; add(f'thumb_0{k+1}_l', pr, mat(p[k], frame(x, y))); pr = f'thumb_0{k+1}_l'
    for n, a, b, t in (('lowerarm_twist_02_l', el, wr, 1/3), ('lowerarm_twist_01_l', el, wr, 2/3)): add(n, 'lowerarm_l', mat(a + (b - a) * t, Rf))
    for n, a, b, t in (('upperarm_twist_01_l', sh, el, 1/3), ('upperarm_twist_02_l', sh, el, 2/3)): add(n, 'upperarm_l', mat(a + (b - a) * t, Ru))
    # --- leg ---
    hp, kn, an, bl, tp = (L[k] for k in ('thigh', 'calf', 'foot', 'ball', 'toe'))
    xt, xc = norm(hp - kn), norm(kn - an)
    fwd = norm((tp - an) * [1, 1, 0]); kb = -norm(fwd + np.array([0, -1.2, 0]))      # knee points between body-forward and toe line
    add('thigh_l', 'pelvis', mat(hp, frame(xt, kb))); add('calf_l', 'thigh_l', mat(kn, frame(xc, kb)))
    add('foot_l', 'calf_l', mat(an, frame([0, 0, 1], -fwd))); add('ball_l', 'foot_l', mat(bl, frame(fwd, [0, 0, 1])))
    for n, a, b, t in (('calf_twist_02_l', kn, an, 1/3), ('calf_twist_01_l', kn, an, 2/3)): add(n, 'calf_l', mat(a + (b - a) * t, J['calf_l'][:3, :3]))
    for n, a, b, t in (('thigh_twist_01_l', hp, kn, 1/3), ('thigh_twist_02_l', hp, kn, 2/3)): add(n, 'thigh_l', mat(a + (b - a) * t, J['thigh_l'][:3, :3]))
    for n in [k for k in J if k.endswith('_l')]:
        q = par[n]; add(n[:-1] + 'r', q[:-1] + 'r' if q.endswith('_l') else q, mirror(J[n]))
    # --- IK helpers, exactly as on SK_Mannequin ---
    add('ik_foot_root', 'root', np.eye(4)); add('ik_foot_l', 'ik_foot_root', J['foot_l']); add('ik_foot_r', 'ik_foot_root', J['foot_r'])
    add('ik_hand_root', 'root', np.eye(4)); add('ik_hand_gun', 'ik_hand_root', J['hand_r']); add('ik_hand_l', 'ik_hand_gun', J['hand_l']); add('ik_hand_r', 'ik_hand_gun', J['hand_r'])
    add('interaction', 'root', np.eye(4)); add('center_of_mass', 'root', np.eye(4))
    n_std = len(J)
    # --- extra leaf bones (superset of Manny, ignored by retargeting) ---
    for s, sx in (('l', 1), ('r', -1)):
        e = np.array(EYE) * [sx, 1, 1] + [0, 0, SOLE - ZMIN]; add(f'eye_{s}', 'head', mat(e, frame([0, 0, 1], back)))
    add('pack', 'spine_05', mat(np.array([0, .150, 1.330]) + up, frame([0, 0, 1], back)))
    return J, par, n_std

ZMIN = float(np.load(f'{WORK}/body2.npz')['v'][:, 2].min() * H_SCALE) if os.path.exists(f'{WORK}/body2.npz') else 0.
EYE = np.array([.03291, -.12182, 1.57371]) * H_SCALE

def order(J, par):
    """depth first order, parents first"""
    out = []; kids = {}
    for n in J: kids.setdefault(par[n], []).append(n)
    def rec(n):
        out.append(n); [rec(k) for k in kids.get(n, [])]
    rec('root'); return out

def save():
    J, par, n = build(); o = order(J, par)
    json.dump(dict(order=o, parent=par, M={k: J[k].tolist() for k in o}, n_std=n), open(f'{WORK}/skeleton.json', 'w'), indent=0)
    return J, par, n
def load():
    d = json.load(open(f'{WORK}/skeleton.json')); return {k: np.array(d['M'][k]) for k in d['order']}, d['parent'], d['order']
if __name__ == '__main__':
    J, par, n = save(); print('bones', len(J), 'standard', n)

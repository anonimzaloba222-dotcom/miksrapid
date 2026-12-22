"""MakeHuman hm08 base mesh + CC0 targets -> the survivor's body and joints, in glTF space (Y up, +Z front, m)."""
import os, json, gzip, numpy as np
SP = '/tmp/claude-0/s/455328683402/scratchpad'
DATA = os.environ.get('MPFB_DATA', SP + '/dl/character/mpfb2/src/mpfb/data')
BODY_H, SOLE = 1.775, 0.025          # barefoot height; boot sole lifts the body

def read_obj():
    v, vt, faces, groups, g = [], [], [], [], None
    for l in open(DATA + '/3dobjs/base.obj'):
        p = l.split()
        if not p: continue
        if p[0] == 'v': v.append([float(x) for x in p[1:4]])
        elif p[0] == 'vt': vt.append([float(x) for x in p[1:3]])
        elif p[0] == 'g': g = p[1]
        elif p[0] == 'f':
            faces.append([tuple(int(i) - 1 for i in c.split('/')[:2]) for c in p[1:]]); groups.append(g)
    return np.array(v), np.array(vt), faces, groups

def target(name, n):
    d = np.zeros((n, 3))
    with gzip.open(f'{DATA}/targets/{name}.target.gz', 'rt') as f:
        for l in f:
            p = l.split()
            if len(p) == 4 and l[0] != '#':
                d[int(p[0])] = [float(x) for x in p[1:]]
    return d

# about 45 years, lean and wiry, mostly european with some other ancestry
MACRO_AGE = {'young': 0.66, 'old': 0.34}
MUSCLE = {'averagemuscle': 0.55, 'maxmuscle': 0.45}
WEIGHT = {'averageweight': 0.65, 'minweight': 0.35}
RACE = {'caucasian': 0.80, 'asian': 0.08, 'african': 0.12}

# distinctive, deliberately asymmetric face
DETAIL = {
 'nose/nose-hump-incr': .55, 'nose/nose-scale-vert-incr': .2, 'nose/nose-width2-incr': .25,
 'nose/nose-point-down': .25, 'nose/nose-trans-in': .0,
 'head/head-rectangular': .35, 'head/head-fat-decr': .35, 'head/head-age-incr': .25,
 'chin/chin-width-incr': .35, 'chin/chin-prominent-incr': .2, 'chin/chin-bones-incr': .5,
 'cheek/l-cheek-bones-incr': .55, 'cheek/r-cheek-bones-incr': .4,
 'cheek/l-cheek-volume-decr': .45, 'cheek/r-cheek-volume-decr': .6,
 'eyebrows/eyebrows-trans-down': .35, 'eyebrows/eyebrows-angle-down': .15,
 'eyes/l-eye-bag-incr': .5, 'eyes/r-eye-bag-incr': .65, 'eyes/l-eye-push1-in': .25, 'eyes/r-eye-push1-in': .25,
 'eyes/r-eye-eyefold-down': .4, 'eyes/l-eye-eyefold-down': .2,
 'eyes/l-eye-height2-decr': .25, 'eyes/r-eye-height2-decr': .4,
 'mouth/mouth-scale-horiz-incr': .2, 'mouth/mouth-angles-down': .08,
 'mouth/mouth-upperlip-volume-decr': .3,
 'forehead/forehead-nubian-incr': .2,
 'neck/neck-scale-horiz-incr': .25,
 'expression/units/caucasian/mouth-compression': .14,
 'expression/units/caucasian/mouth-open': -.12,
}

def shaped_verts():
    v, vt, faces, groups = read_obj()
    n = len(v)
    out = v.copy()
    def add(name, w):
        nonlocal out
        if w == 0: return
        if not os.path.exists(f'{DATA}/targets/{name}.target.gz'):
            print('missing target', name); return
        out += w * target(name, n)
    for r, wr in RACE.items():
        for a, wa in MACRO_AGE.items():
            add(f'macrodetails/{r}-male-{a}', wr * wa)
    for a, wa in MACRO_AGE.items():
        for m, wm in MUSCLE.items():
            for w, ww in WEIGHT.items():
                add(f'macrodetails/universal-male-{a}-{m}-{w}', wa * wm * ww)
                add(f'macrodetails/proportions/male-{a}-{m}-{w}-idealproportions', wa * wm * ww * 0.5)
    for k, w in DETAIL.items():
        add(k, w)
    asym = sorted(f[:-10] for f in os.listdir(DATA + '/targets/asym'))
    rng = np.random.default_rng(7)
    for k in asym:
        if any(s in k for s in ('brown', 'brow', 'eye', 'nose', 'mouth', 'jaw', 'cheek', 'ear', 'temple', 'top')):
            if rng.random() < .3: add('asym/' + k, float(rng.uniform(.12, .3)))
    return out, v, vt, faces, groups

def build():
    """returns dict with verts in final glTF space plus faces/uvs and joint positions"""
    out, v0, vt, faces, groups = shaped_verts()
    body = np.zeros(len(out), bool)
    for f, g in zip(faces, groups):
        if g == 'body':
            for i, _ in f: body[i] = True
    ymin, ymax = out[body, 1].min(), out[body, 1].max()
    s = BODY_H / (ymax - ymin)
    P = out * s
    P[:, 1] += SOLE - ymin * s
    vg = json.load(open(DATA + '/mesh_metadata/basemesh_vertex_groups.json'))
    idx = lambda name: np.concatenate([np.arange(a, b + 1) for a, b in vg[name]])
    return dict(P=P, vt=vt, faces=faces, groups=groups, body=body, vg=vg, idx=idx, scale=s)

def joint(B, spec):
    P = B['P']
    if spec['strategy'] == 'CUBE': return P[B['idx'](spec['cube_name'])].mean(0)
    if spec['strategy'] == 'MEAN': return P[spec['vertex_indices']].mean(0)
    if spec['strategy'] == 'VERTEX': return P[spec['vertex_index']]
    raise ValueError(spec['strategy'])

def rig_bones(B):
    """[(name, parent, head, tail, roll)] in glTF space"""
    d = json.load(open(DATA + '/rigs/standard/rig.game_engine.json'))
    d = d.get('bones', d)
    bones = {}
    for k, b in d.items():
        h, t = joint(B, b['head']), joint(B, b['tail'])
        if k == 'Root':
            h, t = np.zeros(3), np.array([0, 0.25, 0.])
        bones[k] = [k, b['parent'] or None, h, t, float(b['roll'])]
    # parents before children
    order, seen = [], set()
    def visit(k):
        if k in seen: return
        if bones[k][1]: visit(bones[k][1])
        seen.add(k); order.append(tuple(bones[k]))
    for k in bones: visit(k)
    P, idx = B['P'], B['idx']
    c = lambda n: P[idx(n)].mean(0)
    fwd = np.array([0, 0, 0.04])
    for s in 'lr':
        e = c(f'joint-{s}-eye')
        order.append((f'eye_{s}', 'head', e, e + fwd, 0.0))
    jw = c('joint-jaw')
    order.append(('jaw', 'head', jw, jw + np.array([0, -0.04, 0.075]), 0.0))
    s3 = [b for b in order if b[0] == 'spine_03'][0]
    pel = [b for b in order if b[0] == 'pelvis'][0]
    thr = [b for b in order if b[0] == 'thigh_r'][0]
    base = s3[2]
    bp = np.array([0, base[1] + 0.20, base[2] - 0.17])
    order.append(('spring_backpack', 'spine_03', bp, bp + [0, -0.24, -0.02], 0.0))
    br = np.array([0, bp[1] - 0.34, bp[2] - 0.08])
    order.append(('spring_bedroll', 'spring_backpack', br, br + [0, -0.08, 0], 0.0))
    bt = np.array([0.19, pel[2][1] + 0.02, pel[2][2] - 0.07])
    order.append(('spring_bottle', 'pelvis', bt, bt + [0, -0.16, 0], 0.0))
    kn = thr[2] + np.array([-0.11, -0.10, 0.0])
    order.append(('spring_knife', 'thigh_r', kn, kn + [0, -0.18, 0], 0.0))
    return order

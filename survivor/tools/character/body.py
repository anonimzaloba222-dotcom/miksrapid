"""Subdivided body with weights, face morphs and anatomical masks; the skin pieces that stay visible."""
import os, json, numpy as np
from PIL import Image
from scipy.spatial import cKDTree
import base, geo
from geo import Mesh, smoothstep

ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../assets'))
SKEL = json.load(open(ASSETS + '/skeleton.json'))['bones']
BI = {b['name']: i for i, b in enumerate(SKEL)}
HEAD = {b['name']: np.array(b['head']) for b in SKEL}
MORPHS = {'blink_l': [('eye-left-closure', 1)], 'blink_r': [('eye-right-closure', 1)],
          'brow_down': [('eyebrows-left-down', 1), ('eyebrows-right-down', 1)],
          'mouth_open': [('mouth-open', 1)], 'squint': [('eye-left-slit', 1), ('eye-right-slit', 1)]}

def base_weights(n):
    w = json.load(open(base.DATA + '/rigs/standard/weights.game_engine.json'))['weights']
    W = np.zeros((n, len(SKEL)))
    for bone, lst in w.items():
        for i, v in lst: W[i, BI[bone]] += v
    return W

class Body:
    def __init__(s):
        B = s.B = base.build()
        P = B['P']; n = len(P)
        W = base_weights(n)
        M = {}
        for name, parts in MORPHS.items():
            d = np.zeros((n, 3))
            for t, k in parts: d += k * base.target('expression/units/caucasian/' + t, n) * B['scale']
            M[name] = d
        faces = [f for f, g in zip(B['faces'], B['groups']) if g == 'body']
        F = [[i for i, _ in f] for f in faces]
        UV = [B['vt'][[t for _, t in f]] for f in faces]
        # anatomical masks painted in the MakeHuman UV layout
        for key in ('lips', 'face', 'eyelids', 'ears', 'fingernails'):
            im = np.asarray(Image.open(f'{base.DATA}/textures/mpfb_{key}.jpg').convert('L'), float) / 255
            h, w = im.shape
            a = np.zeros((n, 1))
            for f, u in zip(F, UV):
                for i, (tu, tv) in zip(f, u):
                    a[i, 0] = max(a[i, 0], im[min(h - 1, int((1 - tv) * h)), min(w - 1, int(tu * w))])
            M['_' + key] = a
        m = Mesh(P, F, UV, W, M).compact()
        s.mesh = m.subdivide()
        s.N = s.mesh.normals()
        s.tree = cKDTree(s.mesh.V)
        V = s.mesh.V
        lips = s.mesh.M['_lips'][:, 0] > .5
        s.mouth = V[lips].mean(0)
        s.eye = {k: HEAD['eye_' + k] for k in 'lr'}
        hw = s.weight(['head', 'jaw'])
        near = (np.abs(V[:, 0]) < .01) & (hw > .5)
        s.nose = V[near][np.argmax(V[near][:, 2])]
        chin = near & (V[:, 2] > s.mouth[2] - .03) & (V[:, 1] < s.mouth[1])
        s.chin = V[chin][np.argmin(V[chin][:, 1])]
        s.top = V[:, 1].max()

    def weight(s, names, W=None):
        W = s.mesh.W if W is None else W
        idx = [BI[n] for n in BI if any(n == k or n.startswith(k) for k in names)]
        return W[:, idx].sum(1)

    def signed(s, P):
        """signed distance to the body (positive outside) and the normal at the nearest point"""
        _, i = s.tree.query(P, k=4)
        d = P[:, None, :] - s.mesh.V[i]
        sd = (d * s.N[i]).sum(2)
        return sd[:, 0], s.N[i[:, 0]]

    def arm(s, W): return s.weight(['upperarm', 'lowerarm', 'hand', 'thumb', 'index', 'middle', 'ring', 'pinky'], W)
    def handw(s, W): return s.weight(['hand_', 'thumb', 'index', 'middle', 'ring', 'pinky'], W)

    def tipness(s, W):
        t = np.zeros(len(W))
        for f in ('index', 'middle', 'ring', 'pinky'):
            for side in 'lr':
                t += W[:, BI[f'{f}_02_{side}']] * .62 + W[:, BI[f'{f}_03_{side}']]
        for side in 'lr':
            t += W[:, BI[f'thumb_02_{side}']] * .25 + W[:, BI[f'thumb_03_{side}']]
        return t

    def neckline(s, V, back=1.515, front=1.425):
        fr = smoothstep(-.01, .08, V[:, 2])
        return back - (back - front) * fr * (1 - smoothstep(.02, .085, np.abs(V[:, 0])))

    def skin_head(s):
        m = s.mesh
        f = np.maximum(s.neckline(m.V) - m.V[:, 1], np.abs(m.V[:, 0]) - .12)
        return m.clip(f)

    def skin_fingers(s):
        m = s.mesh
        f = np.where(s.handw(m.W) > .5, .36 - s.tipness(m.W), 1.0)
        return m.clip(f)

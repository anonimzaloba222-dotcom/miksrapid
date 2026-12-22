"""Independent read-back of assets/anims.glb (own glTF FK, no retarget code): loop seams and foot slide."""
import json, struct, os
import numpy as np
from scipy.spatial.transform import Rotation as Rot
A = os.path.join(os.path.dirname(__file__), '..', '..', 'assets')
b = open(os.path.join(A, 'anims.glb'), 'rb').read()
n = struct.unpack('<I', b[12:16])[0]; g = json.loads(b[20:20+n]); bin_ = b[28+n:]
meta = json.load(open(os.path.join(A, 'anims.json')))['clips']
def acc(i):
    a = g['accessors'][i]; v = g['bufferViews'][a['bufferView']]
    k = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[a['type']]
    return np.frombuffer(bin_, '<f4', a['count']*k, v['byteOffset']).reshape(a['count'], k)
nodes = g['nodes']; names = [x['name'] for x in nodes]
parent = {c: i for i, x in enumerate(nodes) for c in x.get('children', [])}
def depth(i): return 0 if i not in parent else 1+depth(parent[i])
order = sorted(range(len(nodes)), key=depth)
print(f"{'clip':12s} {'dur':>5s} {'speed':>5s} {'seam_mm':>8s} {'slide_mm/f mean/max':>20s}")
for an in g['animations']:
    F = len(acc(an['samplers'][0]['input']))
    tr = [np.tile(x['translation'], (F, 1)) for x in nodes]; ro = [np.tile(x['rotation'], (F, 1)) for x in nodes]
    for c in an['channels']:
        v = acc(an['samplers'][c['sampler']]['output'])
        (tr if c['target']['path'] == 'translation' else ro)[c['target']['node']] = v
    W = {}
    for i in order:
        M = np.tile(np.eye(4), (F, 1, 1)); M[:, :3, :3] = Rot.from_quat(ro[i]).as_matrix(); M[:, :3, 3] = tr[i]
        W[i] = W[parent[i]] @ M if i in parent else M
    P = {names[i]: W[i][:, :3, 3] for i in W}
    m = meta[an['name']]; name = an['name']
    seam = max(np.linalg.norm(p[-1]-p[0]) for p in P.values())*1000 if m['loop'] else float('nan')
    v = np.zeros(3); sp = m['speed']
    v = np.array({'walk_back': [0, 0, -sp], 'strafe_l': [sp, 0, 0], 'strafe_r': [-sp, 0, 0]}.get(name, [0, 0, sp]))
    w = m.get('yawRate', 0); slide = []
    for sd in 'lr':
        ball = P['ball_'+sd]
        for t0, t1 in m['footDown'][sd]:
            for k in range(int(round(t0*30)), min(int(round(t1*30))-1, F-1)):
                a = Rot.from_euler('y', w*k/30).apply(ball[k]) + v*k/30
                c = Rot.from_euler('y', w*(k+1)/30).apply(ball[k+1]) + v*(k+1)/30
                slide.append(np.linalg.norm((c-a)[[0, 2]])*1000)
    print(f"{name:12s} {m['duration']:5.2f} {sp:5.2f} {seam:8.3f} {np.mean(slide) if slide else 0:9.2f} / {max(slide) if slide else 0:6.2f}")

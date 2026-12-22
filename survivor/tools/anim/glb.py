"""Writes the skeleton (no mesh) plus animations as a binary glTF."""
import json, struct
import numpy as np
from retarget import *

SKIP = ('Root', 'eye_', 'jaw', 'spring_')   # left for the engine to drive

def write(path, clips):
    buf = bytearray(); views = []; accs = []
    def acc(a, typ, minmax=False):
        a = np.asarray(a, '<f4'); b = a.tobytes()
        views.append({'buffer': 0, 'byteOffset': len(buf), 'byteLength': len(b)}); buf.extend(b)
        d = {'bufferView': len(views)-1, 'componentType': 5126, 'count': len(a), 'type': typ}
        if minmax: d['min'] = [float(a.min())]; d['max'] = [float(a.max())]
        accs.append(d); return len(accs)-1
    nodes = []
    for j, n in enumerate(rig.names):
        p = rig.parent[j]
        L = rig.M[j] if p < 0 else np.linalg.inv(rig.M[p]) @ rig.M[j]
        node = {'name': n, 'translation': L[:3, 3].tolist(), 'rotation': m2q(L[:3, :3]).tolist()}
        ch = [k for k, q in enumerate(rig.parent) if q == j]
        if ch: node['children'] = ch
        nodes.append(node)
    anims = []
    for name, c in clips.items():
        D, pelvis = c['D'], c['pelvis']
        if c['loop']:
            D = np.concatenate([D, D[:1]]); pelvis = np.concatenate([pelvis, pelvis[:1]])
        F = len(D); t = acc(np.arange(F)/FPS, 'SCALAR', True)
        samplers, channels = [], []
        def add(node, path_, out):
            samplers.append({'input': t, 'output': out, 'interpolation': 'LINEAR'})
            channels.append({'sampler': len(samplers)-1, 'target': {'node': node, 'path': path_}})
        for j, n in enumerate(rig.names):
            if n.startswith(SKIP): continue
            p = rig.parent[j]
            # node local rotation = restworld(parent)^-1 Dparent^-1 D restworld
            W = D[:, j] @ rig.Rrest[j]
            Wp = D[:, p] @ rig.Rrest[p]
            q = m2q(Wp.swapaxes(1, 2) @ W)
            for f in range(1, F):
                if q[f] @ q[f-1] < 0: q[f] = -q[f]
            add(j, 'rotation', acc(q, 'VEC4'))
        j = rig.i['pelvis']; p = rig.parent[j]
        Mp = np.linalg.inv(rig.M[p])
        add(j, 'translation', acc(pelvis @ Mp[:3, :3].T + Mp[:3, 3], 'VEC3'))
        anims.append({'name': name, 'samplers': samplers, 'channels': channels})
    gl = {'asset': {'version': '2.0', 'generator': 'survivor/tools/anim'}, 'scene': 0,
          'scenes': [{'nodes': [k for k, p in enumerate(rig.parent) if p < 0]}], 'nodes': nodes, 'animations': anims,
          'accessors': accs, 'bufferViews': views, 'buffers': [{'byteLength': len(buf)}]}
    js = json.dumps(gl, separators=(',', ':')).encode(); js += b' '*(-len(js) % 4); buf.extend(b'\0'*(-len(buf) % 4))
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 12+8+len(js)+8+len(buf)))
        f.write(struct.pack('<II', len(js), 0x4E4F534A) + js)
        f.write(struct.pack('<II', len(buf), 0x004E4942) + bytes(buf))

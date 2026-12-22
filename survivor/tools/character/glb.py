"""Minimal skinned glTF 2.0 binary writer (rest matrices come verbatim from skeleton.json)."""
import io, json, struct, numpy as np
from PIL import Image

class GLB:
    def __init__(s, skel):
        s.bin = bytearray(); s.g = dict(asset=dict(version='2.0', generator='survivor character builder'),
            scene=0, scenes=[dict(nodes=[])], nodes=[], meshes=[], skins=[], materials=[], textures=[], images=[],
            samplers=[dict(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)], accessors=[], bufferViews=[])
        world = [np.array(b['matrix']).reshape(4, 4).T for b in skel]
        idx = {b['name']: i for i, b in enumerate(skel)}
        for i, b in enumerate(skel):
            L = world[i] if b['parent'] is None else np.linalg.inv(world[idx[b['parent']]]) @ world[i]
            U, _, Vt = np.linalg.svd(L[:3, :3]); R = U @ Vt
            s.g['nodes'].append(dict(name=b['name'], translation=[float(x) for x in L[:3, 3]], rotation=quat(R)))
        for i, b in enumerate(skel):
            if b['parent']: s.g['nodes'][idx[b['parent']]].setdefault('children', []).append(i)
        ibm = np.array([np.linalg.inv(w).T.flatten() for w in world], np.float32)
        s.g['skins'].append(dict(joints=list(range(len(skel))), inverseBindMatrices=s.acc(ibm, 'MAT4', 5126)))
        s.g['scenes'][0]['nodes'] = [idx[b['name']] for b in skel if b['parent'] is None]
        s.mats = {}

    def view(s, data, target=None):
        while len(s.bin) % 4: s.bin.append(0)
        v = dict(buffer=0, byteOffset=len(s.bin), byteLength=len(data))
        if target: v['target'] = target
        s.bin += data; s.g['bufferViews'].append(v); return len(s.g['bufferViews']) - 1

    def acc(s, arr, type_, ctype, target=None, minmax=False, normalized=False):
        a = dict(bufferView=s.view(arr.tobytes(), target), componentType=ctype, count=len(arr), type=type_)
        if minmax: a['min'] = [float(x) for x in arr.min(0)]; a['max'] = [float(x) for x in arr.max(0)]
        if normalized: a['normalized'] = True
        s.g['accessors'].append(a); return len(s.g['accessors']) - 1

    def texture(s, arr, name, quality=88):
        im = Image.fromarray(arr)
        b = io.BytesIO()
        if im.mode == 'RGBA': im.save(b, 'PNG', optimize=True); mime = 'image/png'
        else: im.save(b, 'JPEG', quality=quality); mime = 'image/jpeg'
        s.g['images'].append(dict(bufferView=s.view(b.getvalue()), mimeType=mime, name=name))
        s.g['textures'].append(dict(source=len(s.g['images']) - 1, sampler=0))
        return len(s.g['textures']) - 1

    def material(s, name, color=(1, 1, 1, 1), rough=1.0, metal=0.0, base=None, normal=None, orm=None,
                 alpha=None, double=False, extras=None, occlusion=True, normal_scale=1.0, ext=None):
        pbr = dict(baseColorFactor=list(color), roughnessFactor=rough, metallicFactor=metal)
        m = dict(name=name, pbrMetallicRoughness=pbr)
        if base is not None: pbr['baseColorTexture'] = dict(index=s.texture(base, name + '_base', 90))
        if normal is not None: m['normalTexture'] = dict(index=s.texture(normal, name + '_normal', 90), scale=normal_scale)
        if orm is not None:
            t = s.texture(orm, name + '_orm', 85)
            pbr['metallicRoughnessTexture'] = dict(index=t)
            if occlusion: m['occlusionTexture'] = dict(index=t)
        if alpha == 'MASK': m['alphaMode'] = 'MASK'; m['alphaCutoff'] = 0.35
        elif alpha: m['alphaMode'] = alpha
        if double: m['doubleSided'] = True
        if extras: m['extras'] = extras
        if ext:
            m['extensions'] = ext
            s.g.setdefault('extensionsUsed', [])
            for k in ext:
                if k not in s.g['extensionsUsed']: s.g['extensionsUsed'].append(k)
        s.g['materials'].append(m); s.mats[name] = len(s.g['materials']) - 1

    def mesh(s, name, mat, m, morphs=(), vcolor=None):
        T, U = m.tris()
        N = m.normals()
        corner_v = T.reshape(-1)
        uv = U.reshape(-1, 2)
        key = np.c_[corner_v, np.round(uv * 16384)]
        uniq, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        vi = corner_v[first]
        pos = m.V[vi].astype(np.float32); nor = N[vi].astype(np.float32)
        t = uv[first].astype(np.float32); t[:, 1] = 1 - t[:, 1]
        W = m.W[vi]
        J = np.argsort(-W, axis=1)[:, :4]
        w = np.take_along_axis(W, J, 1)
        w[w < .004] = 0
        bad = w.sum(1) <= 0
        assert not bad.any(), (name, int(bad.sum()), 'unweighted vertices')
        w = w / w.sum(1, keepdims=True)
        J = np.where(w > 0, J, 0)
        attrs = dict(POSITION=s.acc(pos, 'VEC3', 5126, 34962, True), NORMAL=s.acc(nor, 'VEC3', 5126, 34962),
                     TEXCOORD_0=s.acc(t, 'VEC2', 5126, 34962), JOINTS_0=s.acc(J.astype(np.uint8), 'VEC4', 5121, 34962),
                     WEIGHTS_0=s.acc(w.astype(np.float32), 'VEC4', 5126, 34962))
        inv = inv.reshape(-1)
        itype = (np.uint16, 5123) if len(vi) < 65535 else (np.uint32, 5125)
        prim = dict(attributes=attrs, indices=s.acc(inv.astype(itype[0]), 'SCALAR', itype[1], 34963), material=s.mats[mat])
        mesh = dict(name=name, primitives=[prim])
        if morphs:
            targets = []
            for k in morphs:
                d = m.M.get(k, np.zeros_like(m.V))[vi].astype(np.float32)
                d[np.abs(d) < 2e-5] = 0
                targets.append(dict(POSITION=s.acc(d, 'VEC3', 5126, 34962, True)))
            prim['targets'] = targets
            mesh['weights'] = [0.0] * len(morphs); mesh['extras'] = dict(targetNames=list(morphs))
        s.g['meshes'].append(mesh)
        s.g['nodes'].append(dict(name=name, mesh=len(s.g['meshes']) - 1, skin=0))
        s.g['scenes'][0]['nodes'].append(len(s.g['nodes']) - 1)
        return len(T)

    def save(s, path):
        while len(s.bin) % 4: s.bin.append(0)
        s.g['buffers'] = [dict(byteLength=len(s.bin))]
        for k in ('textures', 'images', 'materials'):
            if not s.g[k]: del s.g[k]
        j = json.dumps(s.g, separators=(',', ':')).encode()
        j += b' ' * (-len(j) % 4)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, 28 + len(j) + len(s.bin)))
            f.write(struct.pack('<II', len(j), 0x4E4F534A)); f.write(j)
            f.write(struct.pack('<II', len(s.bin), 0x004E4942)); f.write(bytes(s.bin))

def quat(R):
    t = np.trace(R)
    if t > 0:
        r = np.sqrt(1 + t); w = r / 2; r = .5 / r
        q = [(R[2, 1] - R[1, 2]) * r, (R[0, 2] - R[2, 0]) * r, (R[1, 0] - R[0, 1]) * r, w]
    else:
        i = int(np.argmax(np.diag(R))); j, k = (i + 1) % 3, (i + 2) % 3
        r = np.sqrt(1 + R[i, i] - R[j, j] - R[k, k]); q = [0, 0, 0, 0]
        q[i] = r / 2; r = .5 / r
        q[3] = (R[k, j] - R[j, k]) * r; q[j] = (R[j, i] + R[i, j]) * r; q[k] = (R[k, i] + R[i, k]) * r
    q = np.array(q); return [float(x) for x in q / np.linalg.norm(q)]

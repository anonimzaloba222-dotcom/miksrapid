"""Creates the Blender armature and publishes assets/skeleton.json (matrices read back from a real glTF export)."""
import os, sys, json, struct, numpy as np, bpy, mathutils
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import base
ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../assets'))
to_bl = lambda p: mathutils.Vector((float(p[0]), float(-p[2]), float(p[1])))

def make_armature(bones):
    arm = bpy.data.armatures.new('rig')
    ob = bpy.data.objects.new('rig', arm)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')
    for name, parent, h, t, roll in bones:
        e = arm.edit_bones.new(name)
        e.head, e.tail = to_bl(h), to_bl(t)
        e.roll = roll
        if parent: e.parent = arm.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    return ob

def read_glb(path):
    d = open(path, 'rb').read()
    n = struct.unpack('<I', d[12:16])[0]
    return json.loads(d[20:20 + n]), d[28 + n:]

def node_world(g):
    nodes = g['nodes']
    par = {c: i for i, n in enumerate(nodes) for c in n.get('children', [])}
    def local(n):
        if 'matrix' in n: return np.array(n['matrix']).reshape(4, 4).T
        t = mathutils.Vector(n.get('translation', [0, 0, 0]))
        r = n.get('rotation', [0, 0, 0, 1])
        q = mathutils.Quaternion((r[3], r[0], r[1], r[2]))
        s = mathutils.Vector(n.get('scale', [1, 1, 1]))
        return np.array(mathutils.Matrix.LocRotScale(t, q, s))
    def world(i):
        m = local(nodes[i])
        return world(par[i]) @ m if i in par else m
    return {n.get('name'): world(i) for i, n in enumerate(nodes)}

if __name__ == '__main__':
    bpy.ops.wm.read_factory_settings(use_empty=True)
    B = base.build()
    bones = base.rig_bones(B)
    ob = make_armature(bones)
    # a tiny skinned triangle so the exporter emits the skin
    me = bpy.data.meshes.new('t'); me.from_pydata([(0, 0, 0), (.01, 0, 0), (0, 0, .01)], [], [(0, 1, 2)])
    mo = bpy.data.objects.new('t', me); bpy.context.collection.objects.link(mo)
    mo.vertex_groups.new(name='Root').add([0, 1, 2], 1, 'REPLACE')
    mo.parent = ob; mo.modifiers.new('a', 'ARMATURE').object = ob
    tmp = base.SP + '/character/skel.glb'
    bpy.ops.export_scene.gltf(filepath=tmp, export_format='GLB', export_animations=False, export_def_bones=False)
    g, _ = read_glb(tmp)
    W = node_world(g)
    out = []
    for name, parent, h, t, roll in bones:
        M = W[name]
        assert np.allclose(M[:3, 3], h, atol=1e-4), (name, M[:3, 3], h)
        out.append(dict(name=name, parent=parent, head=[round(float(x), 6) for x in h],
                        tail=[round(float(x), 6) for x in t], matrix=[round(float(x), 7) for x in M.T.flatten()]))
    json.dump(dict(bones=out), open(ASSETS + '/skeleton.json', 'w'))
    print('bones', len(out))
    for b in out:
        print(b['name'], b['parent'], np.round(b['head'], 3))

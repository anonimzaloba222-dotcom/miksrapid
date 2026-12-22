"""Preview renders of character.glb with Cycles.  python render.py OUTDIR view[,view...] [--pose] [--res N] [--morph name]"""
import sys, os, math, numpy as np, bpy, mathutils
from mathutils import Vector, Quaternion
HERE = os.path.dirname(os.path.abspath(__file__))
GLB = os.path.normpath(HERE + '/../../assets/character.glb')
args = sys.argv[1:]
out, views = args[0], args[1].split(',')
res = int(args[args.index('--res') + 1]) if '--res' in args else 1000
samples = int(args[args.index('--samples') + 1]) if '--samples' in args else 32
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=GLB)
arm = [o for o in sc.objects if o.type == 'ARMATURE'][0]
for o in sc.objects:
    if o.name.startswith('Icosphere'): o.hide_render = True
if '--morph' in args:
    nm = args[args.index('--morph') + 1]
    for o in sc.objects:
        if o.type == 'MESH' and o.data.shape_keys and nm in o.data.shape_keys.key_blocks:
            o.data.shape_keys.key_blocks[nm].value = 1
def to_bl(p): return Vector((p[0], -p[2], p[1]))
if '--pose' in args:
    bpy.context.view_layer.objects.active = arm
    def rot(bone, axis_gl, deg):      # rotate about a world axis through the bone head
        pb = arm.pose.bones[bone]
        bpy.context.view_layer.update()
        M = pb.matrix.copy(); h = M.translation.copy()
        R = mathutils.Matrix.Rotation(math.radians(deg), 4, to_bl(axis_gl))
        T = mathutils.Matrix.Translation(h)
        pb.matrix = T @ R @ T.inverted() @ M
    X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    rot('thigh_l', X, -80); rot('calf_l', X, 95); rot('thigh_r', X, 15); rot('calf_r', X, 60)
    rot('spine_01', X, 10); rot('spine_03', Y, 15)
    rot('upperarm_l', X, -70); rot('lowerarm_l', X, -85)
    rot('upperarm_r', Z, -60); rot('lowerarm_r', Z, -70)
    rot('head', Y, -25); rot('index_01_l', X, -40); rot('middle_01_l', X, -40)
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
bg = w.node_tree.nodes['Background']; bg.inputs[0].default_value = (.32, .34, .38, 1); bg.inputs[1].default_value = .8
def sun(d, e, col, angle=.1):
    l = bpy.data.lights.new('s', 'SUN'); l.energy = e; l.color = col; l.angle = angle
    o = bpy.data.objects.new('s', l); sc.collection.objects.link(o)
    o.rotation_euler = to_bl(d).normalized().to_track_quat('Z', 'Y').to_euler()
sun((.6, .65, .55), 3.2, (1, .91, .8), .15)
sun((-.8, .2, .4), .7, (.72, .8, 1), .5)
sun((-.3, .5, -.8), 2.2, (1, .85, .65), .1)
bpy.ops.mesh.primitive_plane_add(size=20)
g = bpy.context.object; gm = bpy.data.materials.new('g'); gm.use_nodes = True
gm.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (.09, .085, .08, 1)
g.data.materials.append(gm)
cam = bpy.data.cameras.new('c'); co = bpy.data.objects.new('c', cam); sc.collection.objects.link(co); sc.camera = co
# name: (target, azimuth deg, elevation deg, distance, focal, (w,h) aspect)
V = {'front': ((0, .92, 0), 0, 3, 4.6, 85, (.62, 1)), 'side': ((0, .92, 0), 90, 3, 4.6, 85, (.62, 1)),
     'back': ((0, .92, 0), 180, 8, 4.6, 85, (.62, 1)), 'q': ((0, .92, 0), 35, 6, 4.6, 85, (.62, 1)),
     'bq': ((0, .92, 0), 145, 10, 4.6, 85, (.62, 1)), 'lside': ((0, .92, 0), -90, 3, 4.6, 85, (.62, 1)),
     'face': ((0, 1.665, .05), 0, 0, .95, 100, (.8, 1)), 'face34': ((0, 1.665, .05), 38, 3, .95, 100, (.8, 1)),
     'profile': ((0, 1.665, .03), 90, 0, 1.0, 100, (.8, 1)), 'eyes': ((0, 1.682, .1), 5, 0, .5, 110, (1.4, .7)),
     'headback': ((0, 1.66, 0), 150, 10, 1.1, 90, (.8, 1)),
     'torso': ((0, 1.28, 0), 15, 4, 2.0, 85, (.9, 1)), 'legs': ((0, .5, 0), 25, 8, 2.6, 85, (.8, 1)),
     'boots': ((0, .14, .05), 35, 20, 1.3, 85, (1.2, 1)), 'hand': ((.5, 1.09, .27), 70, 10, .7, 90, (1, 1)),
     'fpv': ((0, .45, .29), 180, 85, 1.06, 18, (1.4, 1))}
r = sc.render; r.engine = 'CYCLES'; sc.cycles.samples = samples; sc.cycles.use_denoising = True
sc.cycles.transparent_max_bounces = 32
sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'
for name in views:
    for o in sc.objects:
        if o.type == 'MESH' and o.name.startswith('head_'): o.hide_render = name == 'fpv'
    tgt, az, el, dist, f, asp = V[name]
    a, e = math.radians(az), math.radians(el)
    d = Vector((math.sin(a) * math.cos(e), math.sin(e), math.cos(a) * math.cos(e)))
    t = to_bl(tgt)
    co.location = t + to_bl(d) * dist
    co.rotation_euler = to_bl(d).to_track_quat('Z', 'Y').to_euler()
    cam.lens = f; cam.sensor_fit = 'VERTICAL' if asp[1] >= asp[0] else 'HORIZONTAL'; cam.sensor_height = 36; cam.sensor_width = 36
    big = max(asp); r.resolution_x = int(res * asp[0] / big); r.resolution_y = int(res * asp[1] / big)
    r.filepath = f'{out}/{name}{"_pose" if "--pose" in args else ""}.png'
    bpy.ops.render.render(write_still=True)
    print('wrote', r.filepath)

"""Pearl-grey 3D ghost emblem, rendered as a turntable sweep.
usage: blender -b -noaudio -P ghost.py -- <out_dir> <frames> <samples>"""
import bpy, bmesh, sys, math
from mathutils import Vector
OUT, N, SPP = sys.argv[sys.argv.index('--')+1:]
N = int(N)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

def mat(color, rough, metal=0.0, coat=0.0):
    m = bpy.data.materials.new('m'); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color,1); b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal; b.inputs['Coat Weight'].default_value = coat
    b.inputs['Coat Roughness'].default_value = 0.04
    return m
pearl = mat((0.40,0.43,0.49), 0.28, 0.35, 1.0)
black = mat((0.006,0.008,0.012), 0.06, 0.0, 1.0)

root = bpy.data.objects.new('root', None); sc.collection.objects.link(root)
def add(name, bm, m, loc=(0,0,0), scale=(1,1,1)):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(m)
    for p in me.polygons: p.use_smooth = True
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o)
    o.parent = root; o.location = loc; o.scale = scale
    return o

# body: dome, gently flaring skirt, six soft scallops along the hem
SEG, ROWS = 192, 90
bm = bmesh.new(); rings = []
for j in range(ROWS+1):
    v = j/ROWS
    ring = []
    for i in range(SEG):
        a = 2*math.pi*i/SEG
        hem = -1.05 + 0.17*abs(math.sin(3*a + 0.5))**0.8
        if v < 0.62:
            k = v/0.62; z = hem*(1-k) + 0.28*k
            r = 0.80 + 0.17*(1-k)**2 + 0.055*math.sin(6*a+1.0)*(1-k)**1.6
        else:
            k = (v-0.62)/0.38*math.pi/2; z = 0.28 + 0.80*math.sin(k); r = 0.80*math.cos(k)
        ring.append(bm.verts.new((r*math.cos(a), r*math.sin(a), z)))
    rings.append(ring)
for j in range(ROWS):
    for i in range(SEG):
        bm.faces.new((rings[j][i], rings[j][(i+1)%SEG], rings[j+1][(i+1)%SEG], rings[j+1][i]))
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.004)
body = add('body', bm, pearl)
md = body.modifiers.new('s','SOLIDIFY'); md.thickness = 0.05; md.offset = -1

def ball(name, loc, scale, m):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1)
    return add(name, bm, m, loc, scale)
for sx in (-1,1):
    ball('eye', (0.27*sx, -0.725, 0.36), (0.125, 0.09, 0.185), black)
    ball('glint', (0.27*sx+0.038, -0.815, 0.435), (0.032,0.02,0.032), mat((1,1,1),0.1)).active_material.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 1
ball('mouth', (0, -0.792, -0.015), (0.085, 0.05, 0.11), black)

w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
bg = w.node_tree.nodes['Background']; bg.inputs['Color'].default_value = (0.35,0.45,0.65,1); bg.inputs['Strength'].default_value = 0.55
def area(loc, power, color, size):
    l = bpy.data.lights.new('a','AREA'); l.energy = power; l.color = color; l.size = size
    o = bpy.data.objects.new('a',l); sc.collection.objects.link(o); o.location = loc
    o.rotation_euler = (-Vector(loc)).to_track_quat('-Z','Y').to_euler()
area((-3,-3,3), 190, (1,0.96,0.92), 2.2)
area((3.5,0.5,1.0), 150, (0.35,0.70,1.0), 1.5)
area((-2.8,1.8,-0.5), 90, (0.75,0.55,1.0), 1.5)
area((0.5,-3.5,-1.2), 25, (1,1,1), 3)

c = bpy.data.cameras.new('c'); c.lens = 110; cam = bpy.data.objects.new('c', c); sc.collection.objects.link(cam); sc.camera = cam
cam.location = (0,-8.6,0.05); cam.rotation_euler = (math.radians(90),0,0)
sc.render.engine = 'CYCLES'; sc.cycles.samples = int(SPP); sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = 800, 880
sc.render.film_transparent = True; sc.render.use_persistent_data = True
sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'RGBA'
for i in range(N):
    root.rotation_euler.z = math.radians(-32 + 64*i/(N-1)) if N > 1 else 0
    sc.render.filepath = f'{OUT}/g{i:02d}.png'
    bpy.ops.render.render(write_still=True)

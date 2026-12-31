"""XroMax desk set: builds the scene and renders linear EXR layers with light groups.
usage: blender -b -noaudio -P desk_scene.py -- <assets_dir> <out_dir> <percent> <samples> [layers]"""
import bpy, bmesh, sys, os, math, json, random, colorsys
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

A, OUT, PCT, SPP = sys.argv[sys.argv.index('--')+1:][:4]
rest = sys.argv[sys.argv.index('--')+5:]
LAYERS = rest[0].split(',') if rest else ['wall','desk','mon','plants']
random.seed(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

LAYER = {}
def reg(o, layer, group='amb'):
    LAYER.setdefault(layer, []).append(o)
    o.lightgroup = group
    return o

def mat(name, color=(0.5,0.5,0.5), rough=0.5, metal=0.0, spec=0.5, emit=None, strength=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color,1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Specular IOR Level'].default_value = spec
    if emit:
        b.inputs['Emission Color'].default_value = (*emit,1)
        b.inputs['Emission Strength'].default_value = strength
    return m

def texmat(name, folder, scale, rough_mul=1.0, tint=(1,1,1), bump=0.6):
    m = mat(name); nt = m.node_tree; b = nt.nodes['Principled BSDF']
    tc = nt.nodes.new('ShaderNodeTexCoord'); mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (scale,scale,scale)
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])
    def tex(f, data):
        n = nt.nodes.new('ShaderNodeTexImage'); n.projection = 'BOX'; n.projection_blend = 0.2
        n.image = bpy.data.images.load(f'{A}/tex/{folder}/{f}.jpg')
        if data: n.image.colorspace_settings.name = 'Non-Color'
        nt.links.new(mp.outputs['Vector'], n.inputs['Vector']); return n
    d = tex('Diffuse', False)
    mul = nt.nodes.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'
    mul.inputs['Factor'].default_value = 1; mul.inputs['B'].default_value = (*tint,1)
    nt.links.new(d.outputs['Color'], mul.inputs['A']); nt.links.new(mul.outputs['Result'], b.inputs['Base Color'])
    r = tex('Rough', True)
    mr = nt.nodes.new('ShaderNodeMath'); mr.operation = 'MULTIPLY'; mr.inputs[1].default_value = rough_mul
    nt.links.new(r.outputs['Color'], mr.inputs[0]); nt.links.new(mr.outputs[0], b.inputs['Roughness'])
    nm = nt.nodes.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = bump
    nt.links.new(tex('nor_gl', True).outputs['Color'], nm.inputs['Color'])
    nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
    return m

def obj(name, bm, material, loc=(0,0,0)):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o)
    o.location = loc
    if material: me.materials.append(material)
    return o

def box(name, size, loc, material, bevel=0.0, seg=3, taper=1.0):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        t = taper if v.co.z > 0 else 1.0
        v.co = Vector((v.co.x*size[0]*t, v.co.y*size[1]*t, v.co.z*size[2]))
    o = obj(name, bm, material, loc)
    if bevel:
        md = o.modifiers.new('b','BEVEL'); md.width = bevel; md.segments = seg
        for p in o.data.polygons: p.use_smooth = True
        md.harden_normals = True
    return o

def cyl(name, r, h, loc, material, seg=64, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=h)
    o = obj(name, bm, material, loc)
    if bevel:
        md = o.modifiers.new('b','BEVEL'); md.width = bevel; md.segments = 3; md.limit_method = 'ANGLE'
    for p in o.data.polygons: p.use_smooth = len(p.vertices) == 4
    return o

# ---------------------------------------------------------------- room
wood = texmat('wood', 'wood_table_001', 0.9, 0.75, tint=(0.62,0.52,0.46))
plaster = texmat('plaster', 'plastered_wall_02', 0.8, 1.0, tint=(0.10,0.13,0.20), bump=0.5)
alu = mat('alu', (0.32,0.34,0.37), 0.32, 1.0)
alu_dark = mat('aluD', (0.045,0.048,0.055), 0.35, 1.0)
plastic = mat('plastic', (0.012,0.013,0.016), 0.45)
felt = mat('felt', (0.018,0.022,0.032), 0.95, spec=0.2)
white_ceramic = mat('ceramic', (0.72,0.72,0.70), 0.18)

reg(box('desk', (2.0,1.05,0.05), (0,-0.30,-0.025), wood, 0.004), 'desk')
reg(box('wall', (4,0.05,3), (0,0.305,0.6), plaster), 'wall')
reg(box('mat', (0.70,0.27,0.003), (0.015,-0.375,0.0015), felt, 0.0012), 'desk')

# wall light bars (soft vertical tubes, part of the back-light group)
def emit_mat(name, color, strength): return mat(name, (0,0,0), 0.5, emit=color, strength=strength)
for x, col in ((-0.405,(0.25,0.55,1.0)), (0.415,(0.45,0.35,1.0))):
    reg(box('bar', (0.012,0.012,0.36), (x,0.268,0.55), emit_mat(f'bar{x}', col, 5.0), 0.005), 'wall', 'back')
    reg(box('barcap', (0.018,0.018,0.014), (x,0.27,0.364), alu_dark, 0.003), 'wall')
# floating shelf with books and a vase
reg(box('shelf', (0.30,0.09,0.018), (-0.17,0.235,0.765), wood, 0.003), 'wall')
bx = -0.30
for i,(w,h,c) in enumerate([(0.022,0.12,(0.05,0.09,0.2)),(0.018,0.135,(0.6,0.58,0.52)),(0.026,0.11,(0.03,0.16,0.19)),(0.016,0.125,(0.02,0.025,0.035))]):
    reg(box('book', (w,0.07,h), (bx+w/2,0.24,0.774+h/2), mat(f'book{i}',c,0.6), 0.002), 'wall'); bx += w+0.002
reg(cyl('cube_lamp', 0.028, 0.05, (-0.07,0.235,0.799), emit_mat('lantern',(1.0,0.55,0.22),2.2), bevel=0.012), 'wall', 'amb')

# ---------------------------------------------------------------- monitor
SW, SH, SZ = 0.648, 0.432, 0.352
screen_mat = mat('screen', (0.002,0.002,0.003), 0.10, spec=0.35, emit=(1,1,1), strength=1.6)
reg(box('mon_body', (SW+0.016,0.022,SH+0.016), (0,0.012,SZ), alu_dark, 0.004), 'mon')
bm = bmesh.new()
vs = [bm.verts.new((x,0,z)) for x,z in ((-SW/2,-SH/2),(SW/2,-SH/2),(SW/2,SH/2),(-SW/2,SH/2))]
bm.faces.new(vs)
screen = reg(obj('screen', bm, screen_mat, (0,-0.0005,SZ)), 'mon', 'screen')
reg(box('neck', (0.075,0.014,0.20), (0,0.045,0.10), alu, 0.003), 'mon')
reg(box('hinge', (0.075,0.03,0.05), (0,0.032,0.19), alu, 0.004), 'mon')
reg(box('foot', (0.23,0.15,0.008), (0,0.04,0.004), alu, 0.0035), 'mon')
reg(cyl('camdot', 0.0017, 0.001, (0,-0.0002,SZ+SH/2+0.0042), mat('lens',(0.01,0.012,0.02),0.05)), 'mon').rotation_euler.x = math.pi/2

# ---------------------------------------------------------------- keyboard (75%) with backlit legends
def rainbow(name, strength):
    """emission whose hue follows world X"""
    m = mat(name, (0,0,0), 0.5, emit=(1,1,1), strength=strength); nt = m.node_tree
    geo = nt.nodes.new('ShaderNodeNewGeometry'); sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    mr = nt.nodes.new('ShaderNodeMapRange'); hsv = nt.nodes.new('ShaderNodeCombineColor'); hsv.mode = 'HSV'
    nt.links.new(geo.outputs['Position'], sep.inputs[0]); nt.links.new(sep.outputs['X'], mr.inputs['Value'])
    mr.inputs['From Min'].default_value = -0.22; mr.inputs['From Max'].default_value = 0.18
    mr.inputs['To Min'].default_value = 0.48; mr.inputs['To Max'].default_value = 0.93
    nt.links.new(mr.outputs['Result'], hsv.inputs[0]); hsv.inputs[1].default_value = 0.85; hsv.inputs[2].default_value = 1
    nt.links.new(hsv.outputs[0], nt.nodes['Principled BSDF'].inputs['Emission Color'])
    return m
glow = rainbow('underglow', 2.4); legend = rainbow('legend', 3.2)
cap = mat('cap', (0.022,0.025,0.033), 0.5)
cap_light = mat('capL', (0.50,0.52,0.55), 0.42)
cap_accent = mat('capA', (0.015,0.16,0.42), 0.4)
U = 0.0222
rows = [
 [('esc',1),('F1',1),('F2',1),('F3',1),('F4',1),('F5',1),('F6',1),('F7',1),('F8',1),('F9',1),('F10',1),('F11',1),('F12',1),('del',1),('pgup',1)],
 [('`',1),('1',1),('2',1),('3',1),('4',1),('5',1),('6',1),('7',1),('8',1),('9',1),('0',1),('-',1),('=',1),('back',2)],
 [('tab',1.5),*[(c,1) for c in 'QWERTYUIOP'],('[',1),(']',1),('\\',1.5)],
 [('caps',1.75),*[(c,1) for c in 'ASDFGHJKL'],(';',1),("'",1),('enter',2.25)],
 [('shift',2.25),*[(c,1) for c in 'ZXCVBNM'],(',',1),('.',1),('/',1),('shift',1.75),('▲',1)],
 [('ctrl',1.25),('opt',1.25),('cmd',1.25),('',6.25),('cmd',1),('fn',1),('◀',1),('▼',1),('▶',1)]]
KW, KD = 15*U, 6*U
KX, KY = -0.035, -0.375
reg(box('kb_case', (KW+0.016,KD+0.016,0.018), (KX,KY,0.012), alu_dark, 0.006), 'desk')
reg(box('kb_plate', (KW+0.002,KD+0.002,0.0015), (KX,KY,0.0218), glow), 'desk', 'rgb')
reg(box('kb_under', (KW+0.004,KD+0.004,0.002), (KX,KY,0.0032), glow), 'desk', 'rgb')
font = None
for p in ('/usr/share/fonts','/usr/local/share/fonts'):
    for r,_,fs in os.walk(p):
        for f in fs:
            if f.startswith('Inter') and 'Medium' in f: font = bpy.data.fonts.load(os.path.join(r,f))
for ri,row in enumerate(rows):
    x = KX - KW/2; y = KY + KD/2 - U/2 - ri*U
    total = sum(w for _,w in row); scale = 15/total
    for lab,w in row:
        wu = w*U*scale
        m = cap_accent if lab in ('esc','enter') else (cap_light if lab in ('',) else cap)
        reg(box('key', (wu-0.0030,U-0.0030,0.0095), (x+wu/2,y,0.0285), m, 0.0016, 3, 0.88), 'desk')
        if lab:
            cu = bpy.data.curves.new('t','FONT'); cu.body = lab
            cu.size = 0.0078 if len(lab)==1 else 0.0048
            cu.align_x = 'CENTER'; cu.align_y = 'CENTER'
            if font: cu.font = font
            cu.materials.append(legend)
            t = bpy.data.objects.new('lg', cu); sc.collection.objects.link(t)
            t.location = (x+wu/2, y, 0.03345); reg(t, 'desk', 'rgb')
        x += wu

# mouse
def ellipsoid(name, size, loc, material):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=0.5)
    for v in bm.verts:
        z = v.co.z*size[2]
        v.co = Vector((v.co.x*size[0], v.co.y*size[1], max(z, -0.004)))
    o = obj(name, bm, material, loc)
    for p in o.data.polygons: p.use_smooth = True
    return o
MX, MY = 0.205, -0.385
reg(ellipsoid('mouse', (0.062,0.108,0.062), (MX,MY,0.008), mat('mouse',(0.55,0.57,0.6),0.28)), 'desk')
reg(box('wheel', (0.006,0.018,0.006), (MX,MY+0.028,0.0355), plastic, 0.0028), 'desk')
reg(cyl('mglow', 0.034, 0.0025, (MX,MY,0.0042), glow), 'desk', 'rgb').scale = (0.92,1.55,1)

# mug
MGX, MGY = -0.262, -0.335
mug = cyl('mug', 0.034, 0.078, (MGX,MGY,0.042), white_ceramic, bevel=0.004); reg(mug,'desk')
reg(cyl('coffee', 0.0305, 0.002, (MGX,MGY,0.0815), mat('coffee',(0.035,0.012,0.004),0.08)), 'desk')
bpy.ops.mesh.primitive_torus_add(major_radius=0.022, minor_radius=0.0052, location=(MGX-0.036,MGY,0.044), rotation=(math.pi/2,0,0))
h = bpy.context.object; h.data.materials.append(white_ceramic); bpy.ops.object.shade_smooth(); reg(h,'desk')

# ---------------------------------------------------------------- plants (CC0, Poly Haven)
def plant(asset, loc, height, rot):
    path = f'{A}/models/{asset}/{asset}.blend'
    with bpy.data.libraries.load(path) as (src,dst): dst.objects = list(src.objects)
    objs = [o for o in dst.objects if o and o.type=='MESH']
    best = {}
    for o in objs:
        sc.collection.objects.link(o)
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
    s = height/(hi.z-lo.z)
    root = bpy.data.objects.new(asset, None); sc.collection.objects.link(root)
    for o in objs:
        if o.parent is None: o.parent = root
        reg(o,'plants')
    centre = Vector(((lo.x+hi.x)/2, (lo.y+hi.y)/2, lo.z))
    root.scale = (s,s,s); root.rotation_euler.z = rot
    c = centre*s
    rc = Vector((c.x*math.cos(rot)-c.y*math.sin(rot), c.x*math.sin(rot)+c.y*math.cos(rot), c.z))
    root.location = Vector(loc)-rc
    print(asset, 'size', (hi-lo)*s, len(objs))
plant('potted_plant_02', (-0.34,-0.02,0), 0.215, 0.6)
plant('potted_plant_04', (0.318,-0.11,0), 0.165, 2.1)

# ---------------------------------------------------------------- lights and camera
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
bg = w.node_tree.nodes['Background']
bg.inputs['Color'].default_value = (0.10,0.14,0.24,1); bg.inputs['Strength'].default_value = 0.35
w.lightgroup = 'amb'
def area(name, loc, target, power, color, size, group='amb', sizey=None):
    l = bpy.data.lights.new(name,'AREA'); l.energy = power; l.color = color; l.size = size
    if sizey: l.shape = 'RECTANGLE'; l.size_y = sizey
    o = bpy.data.objects.new(name,l); sc.collection.objects.link(o); o.location = loc
    o.rotation_euler = (Vector(target)-Vector(loc)).to_track_quat('-Z','Y').to_euler()
    o.lightgroup = group; o.visible_camera = False
    return o
area('key', (-1.0,-0.55,0.95), (0,-0.25,0), 5.5, (1.0,0.74,0.52), 0.35)
area('fill', (1.1,-0.7,0.6), (0,-0.2,0.1), 2.0, (0.45,0.65,1.0), 0.8)
area('top', (0.1,-0.35,1.35), (0,-0.25,0), 2.2, (0.85,0.9,1.0), 0.6)
area('bias', (0,0.075,SZ), (0,0.3,SZ), 3.2, (1,1,1), 0.56, 'back', 0.30)
area('shelfwarm', (-0.17,0.19,0.74), (-0.17,0.28,0.4), 0.35, (1.0,0.6,0.3), 0.2)

cam_data = bpy.data.cameras.new('cam'); cam = bpy.data.objects.new('cam', cam_data)
sc.collection.objects.link(cam); sc.camera = cam
CAM = Vector((0.045,-1.52,0.80)); TGT = Vector((0.0,0.0,0.265))
cam.location = CAM
cam.rotation_euler = (TGT-CAM).to_track_quat('-Z','Y').to_euler()
cam_data.sensor_fit = 'VERTICAL'; cam_data.sensor_height = 36
cam_data.lens = 36/1.28*(TGT-CAM).length
cam_data.dof.use_dof = True
cam_data.dof.focus_distance = (Vector((0,0,SZ-0.02))-CAM).length
cam_data.dof.aperture_fstop = 4.0

# ---------------------------------------------------------------- render
sc.render.engine = 'CYCLES'
sc.cycles.samples = int(SPP); sc.cycles.use_adaptive_sampling = True; sc.cycles.adaptive_threshold = 0.02
sc.cycles.max_bounces = 6; sc.cycles.use_denoising = True; sc.cycles.sample_clamp_indirect = 6
sc.render.resolution_x = 1512; sc.render.resolution_y = 2688; sc.render.resolution_percentage = int(PCT)
sc.render.film_transparent = True; sc.render.use_persistent_data = True
vl = sc.view_layers[0]
GROUPS = ['amb','screen','rgb','back']
for g in GROUPS:
    lg = vl.lightgroups.add(); lg.name = g
vl.cycles.denoising_store_passes = True
sc.use_nodes = True; nt = sc.node_tree; nt.nodes.clear()
rl = nt.nodes.new('CompositorNodeRLayers')
comp = nt.nodes.new('CompositorNodeComposite'); nt.links.new(rl.outputs['Image'], comp.inputs[0])
fo = nt.nodes.new('CompositorNodeOutputFile')
fo.format.file_format = 'OPEN_EXR'; fo.format.color_depth = '16'; fo.format.exr_codec = 'ZIP'; fo.format.color_mode = 'RGBA'
fo.file_slots.clear()
os.makedirs(OUT, exist_ok=True); fo.base_path = OUT
for g in GROUPS + ['alpha']:
    fo.file_slots.new(g)
    if g == 'alpha':
        nt.links.new(rl.outputs['Alpha'], fo.inputs[g]); continue
    dn = nt.nodes.new('CompositorNodeDenoise'); dn.prefilter = 'FAST'
    nt.links.new(rl.outputs['Combined_'+g], dn.inputs['Image'])
    nt.links.new(rl.outputs['Denoising Normal'], dn.inputs['Normal'])
    nt.links.new(rl.outputs['Denoising Albedo'], dn.inputs['Albedo'])
    nt.links.new(dn.outputs[0], fo.inputs[g])

bpy.context.view_layer.update()
def proj(p):
    q = world_to_camera_view(sc, cam, Vector(p))
    W = sc.render.resolution_x*int(PCT)/100; H = sc.render.resolution_y*int(PCT)/100
    return [q.x*W, (1-q.y)*H, q.z]
meta = {
  'screen': [proj((x,-0.0005,z)) for x,z in ((-SW/2,SZ+SH/2),(SW/2,SZ+SH/2),(SW/2,SZ-SH/2),(-SW/2,SZ-SH/2))],
  'desk': {'world': [[-0.4,-0.55],[0.4,-0.55],[0.4,0.05],[-0.4,0.05]]},
  'cam': list(CAM), 'tgt': list(TGT),
  'size': [int(sc.render.resolution_x*int(PCT)/100), int(sc.render.resolution_y*int(PCT)/100)],
  'lens_px': cam_data.lens/36*sc.render.resolution_y*int(PCT)/100,
  'R': [list(r) for r in cam.matrix_world.to_3x3()],
  'kb': proj((KX,KY,0.03)), 'screen_center': proj((0,0,SZ))}
json.dump(meta, open(OUT+'/meta.json','w'))

every = [o for objs in LAYER.values() for o in objs]
for layer in LAYERS:
    for o in every: o.visible_camera = o in LAYER[layer]
    for g in GROUPS+['alpha']: fo.file_slots[GROUPS.index(g) if g in GROUPS else 4].path = f'{layer}_{g}_'
    sc.frame_set(1)
    bpy.ops.render.render()
    print('LAYER DONE', layer, flush=True)

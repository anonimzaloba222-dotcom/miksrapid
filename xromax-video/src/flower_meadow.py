"""Flower meadow wallpaper.  usage: blender -b -noaudio -P flower_meadow.py -- <sky.hdr> <out.png> <samples>"""
import bpy, bmesh, sys, math, random
from mathutils import Vector
HDR, OUT, SPP, *SIZE = sys.argv[sys.argv.index('--')+1:]
RES = tuple(map(int, SIZE)) if SIZE else (1800, 1200)
random.seed(11)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

def mat(color, rough=0.55, trans=0.35):
    m = bpy.data.materials.new('m'); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color,1); b.inputs['Roughness'].default_value = rough
    b.inputs['Emission Color'].default_value = (*color,1); b.inputs['Emission Strength'].default_value = trans*0.35
    return m
def mesh(name, verts, faces, mats, idx):
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces)
    for m in mats: me.materials.append(m)
    for p,i in zip(me.polygons, idx): p.material_index = i; p.use_smooth = True
    return me

stem, leaf = mat((0.05,0.22,0.015),0.6,0.1), mat((0.10,0.34,0.02),0.55,0.3)
def flower(color, centre, petals, length, width, cup):
    V, F, I = [], [], []
    def quadstrip(a, b, mi):
        s = len(V); V.extend(a+b); n = len(a)
        for i in range(n-1): F.append((s+i, s+i+1, s+n+i+1, s+n+i)); I.append(mi)
    H = 1.0
    bend = random.uniform(-.12,.12)
    path = [Vector((bend*(k/5)**2, 0, H*k/5)) for k in range(6)]
    for d in (Vector((.012,0,0)), Vector((0,.012,0))):
        quadstrip([p-d for p in path], [p+d for p in path], 0)
    top = path[-1]
    for p in range(petals):
        a = 2*math.pi*p/petals + random.uniform(-.08,.08)
        u = Vector((math.cos(a), math.sin(a), 0)); v = Vector((-math.sin(a), math.cos(a), 0))
        L, M, R = [], [], []
        for k in range(9):
            f = k/8
            w = width*math.sin(math.pi*min(f*.82+.1,1))**.8
            c = top + u*(length*f) + Vector((0,0,cup*f*f))
            lift = Vector((0,0,.022*(w/width)))
            L.append(c - v*w + lift); M.append(c); R.append(c + v*w + lift)
        quadstrip(L, M, 1); quadstrip(M, R, 1)
    n = 14; s = len(V); r = length*.27
    for ring,(rr,z) in enumerate(((r,0.0),(r*.65,r*.45),(0.001,r*.62))):
        for i in range(n):
            a = 2*math.pi*i/n; V.append(top+Vector((rr*math.cos(a), rr*math.sin(a), z+.01)))
    for ring in range(2):
        for i in range(n):
            F.append((s+ring*n+i, s+ring*n+(i+1)%n, s+(ring+1)*n+(i+1)%n, s+(ring+1)*n+i)); I.append(2)
    for side in (-1,1):
        base = path[2 if side<0 else 3]
        L, R = [], []
        for k in range(6):
            f = k/5; c = base + Vector((side*.24*f, 0, .14*f-.08*f*f)); w = .05*math.sin(math.pi*f*.9+.15)
            L.append(c+Vector((0,-w,0))); R.append(c+Vector((0,w,0)))
        quadstrip(L, R, 3)
    return mesh('fl', V, F, [stem, mat(color), mat(centre,.8,.1), leaf], I)

kinds = []
for col, cen, n, L, W, cup in [
    ((0.85,0.03,0.22),(0.9,0.55,0.01),8,.19,.065,.06), ((1.0,0.30,0.005),(0.12,0.03,0.0),12,.18,.036,.03),
    ((0.82,0.012,0.008),(0.012,0.008,0.008),5,.19,.13,.10), ((0.20,0.07,0.75),(0.95,0.7,0.02),10,.15,.038,.03),
    ((0.93,0.92,0.86),(1.0,0.55,0.0),18,.17,.022,.015), ((1.0,0.68,0.0),(0.45,0.18,0.0),14,.15,.034,.05),
    ((0.02,0.22,0.90),(0.04,0.02,0.2),9,.14,.040,.07), ((0.95,0.22,0.55),(0.9,0.6,0.05),6,.16,.09,.08)]:
    for _ in range(3): kinds.append(flower(col, cen, n, L, W, cup))

def blades():
    V,F,I = [],[],[]
    for b in range(14):
        x,y = random.uniform(-.15,.15), random.uniform(-.15,.15); a = random.uniform(0,6.3)
        h = random.uniform(.35,.8); lean = random.uniform(.05,.35)
        s = len(V)
        for k in range(5):
            f = k/4; c = Vector((x+math.cos(a)*lean*f*f, y+math.sin(a)*lean*f*f, h*f)); w = .013*(1-f)+.001
            V += [c+Vector((-math.sin(a)*w, math.cos(a)*w, 0)), c-Vector((-math.sin(a)*w, math.cos(a)*w, 0))]
        for k in range(4): F.append((s+2*k,s+2*k+1,s+2*k+3,s+2*k+2)); I.append(random.randint(0,1))
    return mesh('gr', V, F, [leaf, stem], I)
grass = [blades() for _ in range(6)]

def put(me, x, y, s, tilt):
    o = bpy.data.objects.new('i', me); sc.collection.objects.link(o); o.location = (x,y,0)
    o.scale = (s,s,s); o.rotation_euler = (random.uniform(-tilt,tilt), random.uniform(-tilt,tilt), random.uniform(0,6.3))
def scatter(n, y0, y1):
    for _ in range(n):
        y = y0*(y1/y0)**random.random()
        yield random.uniform(-1,1)*(y*.75+1.2), y-2.0
for x,y in scatter(5200, 1.0, 45): put(random.choice(grass), x, y, random.uniform(.6,1.0), .1)
for x,y in scatter(2600, 2.2, 45):
    patch = int((math.sin(x*.9+y*.35)+math.sin(y*.7-x*.5)+2)*2)
    k = (patch + (random.randint(0,7) if random.random()<.55 else 0)) % 8
    put(random.choice(kinds[k*3:k*3+3]), x, y, random.uniform(.55,1.0), .22)

bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=400)
me = bpy.data.meshes.new('g'); bm.to_mesh(me); bm.free(); me.materials.append(mat((0.05,0.17,0.01),0.9,0.1))
sc.collection.objects.link(bpy.data.objects.new('ground', me))

w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; nt = w.node_tree
env = nt.nodes.new('ShaderNodeTexEnvironment'); env.image = bpy.data.images.load(HDR)
tc = nt.nodes.new('ShaderNodeTexCoord'); mp = nt.nodes.new('ShaderNodeMapping')
mp.inputs['Rotation'].default_value = (0,0,math.radians(150))
nt.links.new(tc.outputs['Generated'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], env.inputs['Vector'])
hs = nt.nodes.new('ShaderNodeHueSaturation'); hs.inputs['Saturation'].default_value = 1.45; hs.inputs['Value'].default_value = 0.92
nt.links.new(env.outputs['Color'], hs.inputs['Color']); nt.links.new(hs.outputs['Color'], nt.nodes['Background'].inputs['Color'])
sun = bpy.data.lights.new('s','SUN'); sun.energy = 2.5; sun.color = (1,.9,.75)
so = bpy.data.objects.new('s', sun); sc.collection.objects.link(so); so.rotation_euler = (math.radians(48), 0, math.radians(-40))

c = bpy.data.cameras.new('c'); c.lens = 32; cam = bpy.data.objects.new('c', c); sc.collection.objects.link(cam); sc.camera = cam
cam.location = (0,-2.0,1.75); cam.rotation_euler = (math.radians(86), 0, 0)
c.dof.use_dof = True; c.dof.focus_distance = 3.6; c.dof.aperture_fstop = 1.4
sc.render.engine = 'CYCLES'; sc.cycles.samples = int(SPP); sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = RES
if RES[1] > RES[0]: c.lens = 27
sc.view_settings.view_transform = 'Standard'; sc.view_settings.look = 'None'; sc.view_settings.exposure = -0.1
sc.render.image_settings.file_format = 'PNG'; sc.render.filepath = OUT
bpy.ops.render.render(write_still=True)

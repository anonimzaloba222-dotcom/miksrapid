#!/usr/bin/env python
"""Build the scene, unwrap a lightmap, path-trace global illumination with Cycles, export assets/.

    python tools/bake.py [--samples 256] [--size 4096] [--probe-samples 128] [--quick]
"""
import argparse, ctypes, gzip, json, math, os, sys, time

import bpy
import numpy as np
import xatlas
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC, OUT = os.path.join(ROOT, "assets_src"), os.path.join(ROOT, "assets")
sys.path.insert(0, os.path.join(ROOT, "tools", "scene"))

ap = argparse.ArgumentParser()
ap.add_argument("--samples", type=int, default=256)
ap.add_argument("--size", type=int, default=4096)
ap.add_argument("--probe-samples", type=int, default=128)
ap.add_argument("--tex", type=int, default=1024)
ap.add_argument("--quick", action="store_true")
args = ap.parse_args()
if args.quick:
    args.samples, args.probe_samples = 16, 16

SUN_DIR = Vector((-0.865, -0.419, 0.276)).normalized()
SUN_E = (14.0, 9.2, 5.3)
SKY = {"zenith": (0.22, 0.38, 0.75), "horizon": (1.0, 0.66, 0.42), "ground": (0.16, 0.12, 0.08), "strength": 2.2}

T0 = time.time()
def log(*a):
    print(f"[{time.time()-T0:7.1f}s]", *a, flush=True)

def to_rt(a):
    """Blender (x,y,z) -> runtime (x,z,-y)."""
    a = np.asarray(a, dtype=np.float32)
    return np.stack([a[..., 0], a[..., 2], -a[..., 1]], -1)

def srgb_lin(c):
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)

# ---------------------------------------------------------------- scene
bpy.ops.wm.read_factory_settings(use_empty=True)
import build as scene_build
info = scene_build.build(os.path.join(SRC, "textures"))
log("scene built")

mats_meta = json.load(open(os.path.join(SRC, "materials.json")))
LAYERS = mats_meta["order"]
MPT = mats_meta["metersPerTile"]

def parse_mat(name):
    name = name.split(".")[0]
    layer, _, tint = name.partition("#")
    if layer not in LAYERS:
        log("WARN unknown material", name)
        layer = "concrete_wall"
    col = (1.0, 1.0, 1.0)
    if tint:
        col = srgb_lin(tuple(int(tint[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return LAYERS.index(layer), col

# ---------------------------------------------------------------- gather triangles
dg = bpy.context.evaluated_depsgraph_get()
groups = {"opaque": [], "cutout": [], "glass": []}
for inst in dg.object_instances:
    ob = inst.object
    if ob.type not in {"MESH", "CURVE", "FONT", "SURFACE"}:
        continue
    orig = ob.original
    if orig.hide_render:
        continue
    me = ob.to_mesh()
    if me is None or len(me.polygons) == 0:
        continue
    me.calc_loop_triangles()
    nt, nl, nv = len(me.loop_triangles), len(me.loops), len(me.vertices)
    M = np.array(inst.matrix_world, dtype=np.float64)
    co = np.empty(nv * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    co = co @ M[:3, :3].T + M[:3, 3]
    loops = np.empty(nt * 3, np.int32); me.loop_triangles.foreach_get("loops", loops)
    tv = np.empty(nt * 3, np.int32); me.loop_triangles.foreach_get("vertices", tv)
    cn = np.empty(nl * 3, np.float32); me.corner_normals.foreach_get("vector", cn); cn = cn.reshape(-1, 3)
    N3 = np.linalg.inv(M[:3, :3]).T
    nrm = cn[loops] @ N3.T
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    pos = co[tv].reshape(nt, 3, 3).astype(np.float32)
    nrm = nrm.reshape(nt, 3, 3).astype(np.float32)
    if np.linalg.det(M[:3, :3]) < 0:  # mirrored: restore winding
        pos, nrm = pos[:, ::-1], nrm[:, ::-1]
    midx = np.empty(nt, np.int32); me.loop_triangles.foreach_get("material_index", midx)
    slots = [parse_mat(s.material.name if s.material else "concrete_wall") for s in ob.material_slots] or [parse_mat("concrete_wall")]
    midx = np.clip(midx, 0, len(slots) - 1)
    layer = np.array([s[0] for s in slots], np.float32)[midx]
    tint = np.array([s[1] for s in slots], np.float32)[midx]
    if orig.get("keep_uv") and me.uv_layers:
        uvl = me.uv_layers.get("uv0") or me.uv_layers[0]
        u = np.empty(nl * 2, np.float32); uvl.uv.foreach_get("vector", u)
        uv = u.reshape(-1, 2)[loops].reshape(nt, 3, 2)
    else:
        fn = np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])
        ax = np.argmax(np.abs(fn), axis=1)
        sign = np.sign(fn[np.arange(nt), ax])
        sign[sign == 0] = 1
        uv = np.empty((nt, 3, 2), np.float32)
        for a in range(3):
            m = ax == a
            s = sign[m][:, None]
            p = pos[m]
            if a == 0:
                uv[m] = np.stack([p[..., 1] * s, p[..., 2]], -1)
            elif a == 1:
                uv[m] = np.stack([-p[..., 0] * s, p[..., 2]], -1)
            else:
                uv[m] = np.stack([p[..., 0], p[..., 1] * s], -1)
        mpt = np.array([MPT.get(n, 2.0) for n in LAYERS], np.float32)[layer.astype(int)]
        uv /= mpt[:, None, None]
    scale = 0.12 if orig.get("exterior") else (0.55 if orig.get("no_lightmap_detail") else 1.0)
    kind = "glass" if orig.get("glass") else ("cutout" if orig.get("cutout") else "opaque")
    groups[kind].append(dict(pos=pos, nrm=nrm, uv=uv, layer=layer, tint=tint, scale=scale))
    ob.to_mesh_clear()

def concat(parts):
    if not parts:
        return dict(pos=np.zeros((0, 3, 3), np.float32), nrm=np.zeros((0, 3, 3), np.float32),
                    uv=np.zeros((0, 3, 2), np.float32), layer=np.zeros(0, np.float32),
                    tint=np.zeros((0, 3), np.float32), scale=np.zeros(0, np.float32))
    out = {k: np.concatenate([p[k] for p in parts]) for k in ("pos", "nrm", "uv", "layer", "tint")}
    out["scale"] = np.concatenate([np.full(len(p["layer"]), p["scale"], np.float32) for p in parts])
    # drop degenerate triangles
    a = np.linalg.norm(np.cross(out["pos"][:, 1] - out["pos"][:, 0], out["pos"][:, 2] - out["pos"][:, 0]), axis=1)
    return {k: v[a > 1e-9] for k, v in out.items()}

opaque, cutout, glass = concat(groups["opaque"]), concat(groups["cutout"]), concat(groups["glass"])
log("tris opaque", len(opaque["layer"]), "cutout", len(cutout["layer"]), "glass", len(glass["layer"]))

# ---------------------------------------------------------------- lightmap UVs
lit = {k: np.concatenate([opaque[k], cutout[k]]) for k in opaque}
n_op, n_lit = len(opaque["layer"]), len(lit["layer"])
# weld identical corners (per scale class) so coplanar neighbours share a chart
P = (lit["pos"] * lit["scale"][:, None, None]).reshape(-1, 3)
key = np.concatenate([np.round(P * 2000), np.round(lit["nrm"].reshape(-1, 3) * 100)], 1).astype(np.int64)
_, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
# Tiny clutter (litter, leaves, butts) gets one baked texel per facing direction instead of a chart.
I_ = inv.reshape(-1, 3)
e = np.concatenate([I_[:, [0, 1]], I_[:, [1, 2]]])
ncomp, lab = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (len(first),) * 2), directed=False)
tl = lab[I_[:, 0]]
fn = np.cross(P[1::3] - P[0::3], P[2::3] - P[0::3])
tri_area = 0.5 * np.linalg.norm(fn, axis=1)
tiny = np.bincount(tl, tri_area, ncomp)[tl] < 0.012 * (args.size / 4096) ** -1
big = ~tiny
ax = np.argmax(np.abs(fn), 1)
face_dir = ax * 2 + (fn[np.arange(n_lit), ax] > 0)
_, tiny_group = np.unique(tl[tiny] * 6 + face_dir[tiny], return_inverse=True)
ngroups = int(tiny_group.max()) + 1 if tiny.any() else 0
step = 3
per_row = args.size // step
reserve = math.ceil(ngroups / per_row) * step + 4
avail_h = args.size - reserve
area = float(tri_area[big].sum())
big_verts = P[first].astype(np.float32)
big_ind = I_[big].astype(np.uint32)
used = np.unique(big_ind)
remap = np.zeros(len(first), np.uint32); remap[used] = np.arange(len(used))
tpu = math.sqrt(args.size * avail_h * 0.7 / area)
for attempt in range(30):
    atlas = xatlas.Atlas()
    atlas.add_mesh(big_verts[used], remap[big_ind])
    co_ = xatlas.ChartOptions(); co_.max_iterations = 1
    po = xatlas.PackOptions()
    po.padding = 2 if args.size >= 4096 else 1
    po.bilinear = True
    po.texels_per_unit = tpu
    po.resolution = 0
    atlas.generate(co_, po)
    W_, H_ = atlas.width, atlas.height
    log(f"  pack try {attempt}: {tpu:.1f} texels/m -> {W_}x{H_}")
    if W_ <= args.size and H_ <= avail_h:
        break
    tpu *= max(0.6, min(0.95, math.sqrt(args.size * avail_h / (W_ * H_)) * 0.96))
assert W_ <= args.size and H_ <= avail_h and atlas.atlas_count == 1
vmap, ind, uvs = atlas[0]
uv1 = np.zeros((n_lit, 3, 2), np.float32)
uv1[big] = (uvs * np.array([W_, H_]) / args.size)[ind]
tx = (np.arange(ngroups) % per_row) * step + 1
ty = avail_h + 2 + (np.arange(ngroups) // per_row) * step
uv1[tiny] = (np.stack([tx + 0.5, ty + 0.5], 1) / args.size)[tiny_group][:, None, :]
log(f"lightmap: {area:.0f} m2 charted at {tpu:.1f} texels/m, {int(tiny.sum())} tiny tris in {ngroups} texels")

# ---------------------------------------------------------------- bake scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
for m in list(bpy.data.materials):
    bpy.data.materials.remove(m)
scene = bpy.context.scene

images = {}
def tex_image(layer, kind):
    k = (layer, kind)
    if k not in images:
        img = bpy.data.images.load(os.path.join(SRC, "textures", f"{LAYERS[layer]}_{kind}.png"))
        if kind != "albedo":
            img.colorspace_settings.name = "Non-Color"
        images[k] = img
    return images[k]

bake_img = bpy.data.images.new("bake", args.size, args.size, alpha=True, float_buffer=True)

def make_material(layer, tint):
    m = bpy.data.materials.new(f"{LAYERS[layer]}_{len(bpy.data.materials)}")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    out, bsdf = N("ShaderNodeOutputMaterial"), N("ShaderNodeBsdfPrincipled")
    uvn = N("ShaderNodeUVMap"); uvn.uv_map = "uv0"
    def tex(kind):
        t = N("ShaderNodeTexImage"); t.image = tex_image(layer, kind)
        nt.links.new(uvn.outputs["UV"], t.inputs["Vector"])
        return t
    alb = tex("albedo")
    mix = N("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    mix.inputs[7].default_value = (*tint, 1.0)
    nt.links.new(alb.outputs["Color"], mix.inputs[6])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    nm = N("ShaderNodeNormalMap"); nm.uv_map = "uv0"
    nt.links.new(tex("normal").outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.85
    bsdf.inputs["Specular IOR Level"].default_value = 0.15
    if LAYERS[layer] == "leaf":
        nt.links.new(alb.outputs["Alpha"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    target = N("ShaderNodeTexImage"); target.image = bake_img
    uv1n = N("ShaderNodeUVMap"); uv1n.uv_map = "lm"
    nt.links.new(uv1n.outputs["UV"], target.inputs["Vector"])
    nt.nodes.active = target
    return m

matkeys = np.concatenate([lit["layer"][:, None], lit["tint"]], 1)
uniq, midx = np.unique(matkeys.round(4), axis=0, return_inverse=True)
materials = [make_material(int(row[0]), tuple(float(v) for v in row[1:])) for row in uniq]

def make_object(name, mask):
    n = int(mask.sum())
    me = bpy.data.meshes.new(name)
    me.from_pydata(lit["pos"][mask].reshape(-1, 3).tolist(), [], np.arange(n * 3).reshape(-1, 3).tolist())
    assert len(me.polygons) == n
    me.uv_layers.new(name="uv0")
    me.uv_layers.new(name="lm")
    me.uv_layers["uv0"].uv.foreach_set("vector", lit["uv"][mask].reshape(-1).astype(np.float32))
    me.uv_layers["lm"].uv.foreach_set("vector", uv1[mask].reshape(-1))
    me.uv_layers.active = me.uv_layers["lm"]
    for m in materials:
        me.materials.append(m)
    me.polygons.foreach_set("material_index", midx.reshape(-1)[mask].astype(np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(n, bool))
    me.normals_split_custom_set(lit["nrm"][mask].reshape(-1, 3).tolist())
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    return ob

world_ob = make_object("world", big)
tiny_ob = make_object("tiny", tiny) if ngroups else None
if tiny_ob:
    attr = tiny_ob.data.color_attributes.new("bake", "FLOAT_COLOR", "CORNER")
    tiny_ob.data.color_attributes.active_color = attr
log("bake meshes ready,", len(uniq), "materials")

# sky
H, W = 256, 512
el = (np.arange(H) + 0.5) / H * math.pi - math.pi / 2
dy = np.sin(el)[:, None]
z, h, g = (np.array(SKY[k]) for k in ("zenith", "horizon", "ground"))
up = h + (z - h) * np.power(np.clip(dy, 0, 1), 0.45)
dn = h + (g - h) * np.clip(-dy * 6, 0, 1)
sky = np.where(dy > 0, up, dn).astype(np.float32)
sky_px = np.ones((H, W, 4), np.float32)
sky_px[..., :3] = sky[:, None, :]
sky_img = bpy.data.images.new("sky", W, H, alpha=True, float_buffer=True)
sky_img.pixels.foreach_set(sky_px.ravel())
world = bpy.data.worlds.new("w"); scene.world = world
world.use_nodes = True
wt = world.node_tree; wt.nodes.clear()
env = wt.nodes.new("ShaderNodeTexEnvironment"); env.image = sky_img
bg = wt.nodes.new("ShaderNodeBackground"); bg.inputs["Strength"].default_value = SKY["strength"]
wo = wt.nodes.new("ShaderNodeOutputWorld")
wt.links.new(env.outputs["Color"], bg.inputs["Color"])
wt.links.new(bg.outputs[0], wo.inputs["Surface"])

sun = bpy.data.lights.new("sun", "SUN")
sun.energy = max(SUN_E)
sun.color = tuple(c / max(SUN_E) for c in SUN_E)
sun.angle = math.radians(1.2)
sun_ob = bpy.data.objects.new("sun", sun)
sun_ob.rotation_euler = SUN_DIR.to_track_quat("Z", "Y").to_euler()
scene.collection.objects.link(sun_ob)

scene.render.engine = "CYCLES"
cy = scene.cycles
cy.device = "CPU"
cy.samples = args.samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.max_bounces = 8
cy.diffuse_bounces = 6
cy.sample_clamp_indirect = 12.0
cy.use_light_tree = True

def select(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob

def bake(pass_filter):
    select(world_ob)
    cy.samples = args.samples
    bake_img.pixels.foreach_set(np.zeros(args.size * args.size * 4, np.float32))
    bpy.ops.object.bake(type="DIFFUSE", pass_filter=pass_filter, margin=4, margin_type="EXTEND",
                        use_clear=True, target="IMAGE_TEXTURES")
    px = np.empty(args.size * args.size * 4, np.float32)
    bake_img.pixels.foreach_get(px)
    img = px.reshape(args.size, args.size, 4)[..., :3].copy()
    vals = np.zeros((ngroups, 3))
    if tiny_ob:
        select(tiny_ob)
        cy.samples = max(16, args.samples // 2)
        bpy.ops.object.bake(type="DIFFUSE", pass_filter=pass_filter, target="VERTEX_COLORS")
        attr = tiny_ob.data.color_attributes["bake"]
        c = np.empty(len(attr.data) * 4, np.float32)
        attr.data.foreach_get("color", c)
        c = c.reshape(-1, 3, 4)[..., :3].mean(1)
        count = np.bincount(tiny_group, minlength=ngroups)
        for k in range(3):
            vals[:, k] = np.bincount(tiny_group, np.nan_to_num(c[:, k]), ngroups) / count
    return img, vals

sun_ob.hide_render = True
lm, tv = bake({"DIRECT", "INDIRECT"})
log("sky bake done, mean", float(lm.mean()))
sun_ob.hide_render = False
bg.inputs["Strength"].default_value = 0.0
lm2, tv2 = bake({"INDIRECT"})
lm += lm2
tv += tv2
bg.inputs["Strength"].default_value = SKY["strength"]
log("sun-bounce bake done, mean", float(lm.mean()))

# ---------------------------------------------------------------- denoise (OIDN bundled with bpy)
def denoise(img):
    import sysconfig
    libdir = os.path.join(sysconfig.get_paths()["purelib"], "bpy", "lib")
    o = ctypes.CDLL(os.path.join(libdir, "libOpenImageDenoise.so.2"))
    o.oidnNewDevice.restype = o.oidnNewFilter.restype = o.oidnNewBuffer.restype = ctypes.c_void_p
    o.oidnGetBufferData.restype = ctypes.c_void_p
    V = ctypes.c_void_p
    dev = V(o.oidnNewDevice(1))
    o.oidnCommitDevice(dev)
    h, w, _ = img.shape
    nbytes = h * w * 12
    buf = V(o.oidnNewBuffer(dev, ctypes.c_size_t(nbytes)))
    out = V(o.oidnNewBuffer(dev, ctypes.c_size_t(nbytes)))
    data = np.ascontiguousarray(img, np.float32)
    ctypes.memmove(o.oidnGetBufferData(buf), data.ctypes.data, nbytes)
    f = V(o.oidnNewFilter(dev, b"RT"))
    o.oidnSetFilterBool.argtypes = [V, ctypes.c_char_p, ctypes.c_bool]
    o.oidnSetFilterBool(f, b"hdr", True)
    z = ctypes.c_size_t(0)
    for name, b in ((b"color", buf), (b"output", out)):
        o.oidnSetFilterImage(f, name, b, 3, ctypes.c_size_t(w), ctypes.c_size_t(h), z, z, z)
    o.oidnCommitFilter(f)
    o.oidnExecuteFilter(f)
    msg = ctypes.c_char_p()
    if o.oidnGetDeviceError(dev, ctypes.byref(msg)):
        raise RuntimeError(msg.value)
    res = np.ctypeslib.as_array(ctypes.cast(o.oidnGetBufferData(out), ctypes.POINTER(ctypes.c_float)), (h, w, 3)).copy()
    o.oidnReleaseFilter(f); o.oidnReleaseBuffer(buf); o.oidnReleaseBuffer(out); o.oidnReleaseDevice(dev)
    return res

os.makedirs(os.path.join(OUT, "tex"), exist_ok=True)
lm = np.nan_to_num(lm, posinf=0, neginf=0).clip(0, 500)
try:
    lm = denoise(lm)
    log("denoised")
except Exception as e:
    log("WARN denoise failed:", e)

for dx in range(-1, 2):  # 3x3 block per tiny-clutter texel
    for dy in range(-1, 2):
        lm[ty + dy, tx + dx] = np.clip(tv, 0, 500)

def rgb9e5(a):
    a = np.clip(np.nan_to_num(a), 0, 65408).astype(np.float64)
    m = a.max(-1)
    e = np.clip(np.floor(np.log2(np.maximum(m, 1e-20))) + 1 + 15, 0, 31)
    d = np.exp2(e - 15 - 9)
    bump = np.floor(m / d + 0.5) >= 512
    e = e + bump
    d = np.exp2(e - 15 - 9)
    c = np.floor(a / d[..., None] + 0.5).clip(0, 511).astype(np.uint32)
    return c[..., 0] | (c[..., 1] << 9) | (c[..., 2] << 18) | (e.astype(np.uint32) << 27)

def write_gz(name, arr):
    with gzip.open(os.path.join(OUT, name), "wb", compresslevel=7) as f:
        f.write(arr.tobytes())

write_gz("lightmap.bin.gz", rgb9e5(lm))
Image.fromarray((np.clip(lm / (1 + lm), 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)[::-1]).resize((1024, 1024)).save(
    os.path.join(os.environ.get("BAKE_PREVIEW_DIR", "/tmp"), "lightmap_preview.png"))

# ---------------------------------------------------------------- reflection probes
cam = bpy.data.cameras.new("pano"); cam.type = "PANO"
cam.panorama_type = "EQUIRECTANGULAR"
cam_ob = bpy.data.objects.new("pano", cam); scene.collection.objects.link(cam_ob)
cam_ob.rotation_euler = (math.pi / 2, 0, -math.pi / 2)  # image centre = +X
scene.camera = cam_ob
scene.render.resolution_x, scene.render.resolution_y = 512, 256
scene.render.image_settings.file_format = "OPEN_EXR"
scene.render.image_settings.color_depth = "32"
cy.samples = args.probe_samples
cy.use_denoising = True
probes = []
for i, p in enumerate(info["probes"]):
    cam_ob.location = p["pos"]
    path = os.path.join(os.environ.get("BAKE_PREVIEW_DIR", "/tmp"), f"probe{i}.exr")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    px = np.empty(512 * 256 * 4, np.float32); img.pixels.foreach_get(px)
    rgb = px.reshape(256, 512, 4)[::-1, :, :3]  # row 0 = up
    write_gz(f"probe{i}.bin.gz", rgb9e5(rgb))
    bpy.data.images.remove(img)
    a, b = np.array(p["box_min"]), np.array(p["box_max"])
    ra, rb = to_rt(a), to_rt(b)
    probes.append(dict(pos=to_rt(p["pos"]).tolist(), boxMin=np.minimum(ra, rb).tolist(),
                       boxMax=np.maximum(ra, rb).tolist(), file=f"probe{i}.bin.gz", width=512, height=256))
    log("probe", i)

# ---------------------------------------------------------------- decals
def decal_mesh():
    path = os.path.join(SRC, "decals.json")
    if not os.path.exists(path):
        return np.zeros((0, 14), np.float32)
    meta = json.load(open(path))
    atlas_w, atlas_h = Image.open(os.path.join(SRC, "decals.png")).size
    solid = np.flatnonzero(big[:n_op])
    bvh = BVHTree.FromPolygons(lit["pos"][solid].reshape(-1, 3).tolist(), np.arange(len(solid) * 3).reshape(-1, 3).tolist())
    out, skipped = [], 0
    for di, d in enumerate(info["decals"]):
        if d["name"] not in meta:
            log("WARN unknown decal", d["name"])
            continue
        m = meta[d["name"]]
        w, h = (s * d.get("scale", 1.0) for s in m["size"])
        n = Vector(d["normal"]).normalized()
        up = Vector(d["up"])
        up = (up - n * up.dot(n)).normalized()
        right = up.cross(n)
        c = Vector(d["pos"])
        x0, y0, x1, y1 = m["px"]
        nx, ny = max(1, math.ceil(w / 0.2)), max(1, math.ceil(h / 0.2))
        lift = 0.004 + (di % 7) * 0.0004  # later decals sit above earlier ones without z-fighting
        for j in range(ny):
            for i in range(nx):
                q = [(i / nx, j / ny), ((i + 1) / nx, j / ny), ((i + 1) / nx, (j + 1) / ny), (i / nx, (j + 1) / ny)]
                for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                    pts = [c + right * ((s - 0.5) * w) + up * ((t - 0.5) * h) for s, t in tri]
                    cen = (pts[0] + pts[1] + pts[2]) / 3
                    loc, hn, fi, dist = bvh.ray_cast(cen + n * 0.12, -n, 0.3)
                    if fi is None or hn.dot(n) < 0.7:
                        skipped += 1
                        continue
                    fi = int(solid[fi])
                    A, B, C = (Vector(v) for v in lit["pos"][fi])
                    e1, e2 = B - A, C - A
                    d11, d12, d22 = e1.dot(e1), e1.dot(e2), e2.dot(e2)
                    den = d11 * d22 - d12 * d12
                    verts = []
                    for (s, t), p in zip(tri, pts):
                        # project the vertex along -n onto the hit triangle's plane
                        pp = p - n * ((p - A).dot(hn) / n.dot(hn))
                        v = pp - A
                        b1 = (d22 * v.dot(e1) - d12 * v.dot(e2)) / den
                        b2 = (d11 * v.dot(e2) - d12 * v.dot(e1)) / den
                        lmuv = uv1[fi, 0] * (1 - b1 - b2) + uv1[fi, 1] * b1 + uv1[fi, 2] * b2
                        wp = pp + n * lift
                        u = (x0 + (x1 - x0) * s) / atlas_w
                        vv = 1 - (y1 + (y0 - y1) * t) / atlas_h
                        verts.append([*to_rt(wp), *to_rt(hn), u, vv, *lmuv, m.get("rough", 0.7), 1, 1, 1])
                    out.extend(verts)
    log("decals:", len(info["decals"]), "placed,", len(out) // 3, "tris,", skipped, "cells missed")
    return np.array(out, np.float32).reshape(-1, 14)

# ---------------------------------------------------------------- meshes
def interleave(g, lmuv):
    n = len(g["layer"])
    v = np.zeros((n, 3, 14), np.float32)
    v[..., 0:3] = to_rt(g["pos"])
    v[..., 3:6] = to_rt(g["nrm"])
    v[..., 6:8] = g["uv"]
    v[..., 8:10] = lmuv
    v[..., 10] = g["layer"][:, None]
    v[..., 11:14] = g["tint"][:, None, :]
    return v.reshape(-1, 14)

def glass_lm():
    return np.zeros((len(glass["layer"]), 3, 2), np.float32)

meshes = {}
for name, v in (("opaque", interleave(opaque, uv1[:n_op])), ("cutout", interleave(cutout, uv1[n_op:])),
                ("decal", decal_mesh()), ("glass", interleave(glass, glass_lm()))):
    write_gz(f"{name}.bin.gz", v)
    meshes[name] = {"file": f"{name}.bin.gz", "count": len(v)}

# ---------------------------------------------------------------- textures
tex_lists = {"albedo": [], "normal": [], "orm": []}
for i, n in enumerate(LAYERS):
    for kind in tex_lists:
        im = Image.open(os.path.join(SRC, "textures", f"{n}_{kind}.png"))
        im = im.convert("RGBA" if (n == "leaf" and kind == "albedo") else "RGB")
        if im.size != (args.tex, args.tex):
            im = im.resize((args.tex, args.tex), Image.LANCZOS)
        rel = f"tex/{i}_{kind}.webp"
        im.save(os.path.join(OUT, rel), quality=92 if kind == "normal" else 88, method=4)
        tex_lists[kind].append(rel)
decals_png = os.path.join(SRC, "decals.png")
(Image.open(decals_png) if os.path.exists(decals_png) else Image.new("RGBA", (4, 4))).save(
    os.path.join(OUT, "decals.webp"), quality=90, method=4)

# ---------------------------------------------------------------- manifest
def yaw_pitch(pos, look):
    d = to_rt(np.array(look) - np.array(pos))
    d = d / np.linalg.norm(d)
    return math.atan2(-d[0], -d[2]), math.asin(float(d[1]))

colliders = []
for a, b in info["colliders"]:
    ra, rb = to_rt(a), to_rt(b)
    colliders.append([round(float(x), 4) for x in (*np.minimum(ra, rb), *np.maximum(ra, rb))])
sp = info["spawn"]
eye = (sp["pos"][0], sp["pos"][1], sp["pos"][2] + 1.65)
yaw, pitch = yaw_pitch(eye, sp["look"])
shots = []
for s in info["shots"]:
    y, p = yaw_pitch(s["pos"], s["look"])
    shots.append(dict(name=s["name"], pos=to_rt(s["pos"]).tolist(), yaw=y, pitch=p))
manifest = dict(stride=14, meshes=meshes, layers=len(LAYERS), decals="decals.webp", **tex_lists,
                lightmap=dict(file="lightmap.bin.gz", width=args.size, height=args.size),
                sun=dict(dir=to_rt(SUN_DIR).tolist(), irradiance=list(SUN_E)), sky=SKY, probes=probes,
                colliders=colliders, spawn=dict(pos=to_rt(sp["pos"]).tolist(), yaw=yaw, pitch=pitch), shots=shots)
json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)
log("done")

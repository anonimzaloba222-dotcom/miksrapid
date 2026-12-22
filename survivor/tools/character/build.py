"""Builds assets/character.glb.   python build.py [--half]  (half-size textures for quick iteration)"""
import sys, time, os, numpy as np
from body import Body, SKEL, BI, HEAD, ASSETS
import clothes, glb, head, gear, tex, mats, geo
from mats import C

HALF = 2 if '--half' in sys.argv else 1
t0 = time.time()
def log(*a): print(f'[{time.time() - t0:6.1f}s]', *a, flush=True)

b = Body()
sk = b.skin_head(); H = head.Head(b, sk)
fingers = b.skin_fingers()
eyes, cornea, _ = head.eyes(b)
teeth = head.teeth(b)
lashes, brows, hair, beard = head.lashes(b), H.brows(), H.hair(), H.beard()
jk = clothes.jacket(b); lg = clothes.trousers(b); gl = clothes.gloves(b); sh = clothes.shirt(b)
bt = gear.boots(b)
pj, pl, pm, zp = gear.pockets(jk, lg)
sc = gear.scarf(b, jk)
eq, w = gear.equipment(b, jk, lg)
band, case, face = gear.watch(*w, jk, gl)
log('geometry')

# breathing: the chest swells slightly; everything strapped to it follows
def breathe(m):
    P = m.V
    wc = b.weight(['spine_02', 'spine_03', 'clavicle'], m.W)
    k = wc * np.exp(-((P[:, 1] - 1.31) / .12) ** 2)
    d = np.c_[P[:, 0] * .25, np.full(len(P), .012), np.where(P[:, 2] > 0, 1.0, -.35)] * [1, 1, 1]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    m.M['breathe'] = d * (.0065 * k)[:, None]
TORSO = [jk, sh, pj, zp, sc, eq['webbing'], eq['plastic'], eq['metal']]
for m in TORSO: breathe(m)

# name, mesh, material, atlas, look, morphs
L = []
def add(name, m, mat, look, morphs=()): L.append(dict(name=name, m=m, mat=mat, look=look, morphs=morphs))
TB = ('breathe',)
add('head_skin', sk, 'skin_head', 'skin', ('blink_l', 'blink_r', 'brow_down', 'mouth_open', 'squint'))
add('hands_skin', fingers, 'skin_hands', 'hand')
add('head_teeth', teeth, 'teeth', 'teeth', ('mouth_open',))
add('jacket', jk, 'cloth_jacket', 'jacket', TB); add('jacket_pockets', pj, 'cloth_jacket', 'jacket', TB)
add('trousers', lg, 'cloth_legs', 'legs'); add('trousers_pockets', pl, 'cloth_legs', 'legs')
add('shirt', sh, 'cloth_under', 'shirt', TB); add('scarf', sc, 'cloth_under', 'scarf', TB)
add('gear_pack', eq['canvas'], 'cloth_gear', 'canvas'); add('gear_webbing', eq['webbing'], 'cloth_gear', 'web', TB)
add('gear_bedroll', eq['roll'], 'cloth_gear', 'roll'); add('boot_laces', bt['laces'], 'cloth_gear', 'lace'); add('jacket_zipper', zp, 'cloth_gear', 'web', TB)
add('gloves', gl, 'leather', 'glove'); add('boots', bt['leather'], 'leather', 'boot'); add('gear_leather', eq['leather'], 'leather', 'belt'); add('watch_band', band, 'leather', 'belt')
add('boot_eyelets', bt['metal'], 'metal_hw', 'brass'); add('snaps', pm, 'metal_hw', 'brass'); add('gear_metal', eq['metal'], 'metal_hw', 'steel', TB); add('watch_case', case, 'metal_hw', 'steel')
add('boot_soles', bt['sole'], 'rubber_sole', 'rubber'); add('gear_plastic', eq['plastic'], 'plastic_dark', 'plastic', TB); add('watch_face', face, 'plastic_dark', 'dial')

SIZES = dict(skin_head=2048, skin_hands=512, teeth=256, cloth_jacket=2048, cloth_legs=2048, cloth_under=1024, cloth_gear=2048,
             leather=2048, metal_hw=512, rubber_sole=512, plastic_dark=256)
for x in L:
    m = x['m']
    m.M['_arm'] = b.arm(m.W)[:, None]
    for k in ('_lips', '_face', '_ears', '_eyelids', '_fingernails'):
        if k not in m.M: m.M[k] = np.zeros((len(m.V), 1))
ao = tex.vertex_ao([x['m'] for x in L])
for x, a in zip(L, ao): x['ao'] = a
log('ambient occlusion')

# ---------------------------------------------------------------- seams and looks
def arm_off(P): return np.abs(P[:, 0]) < .20
jseams = [mats.plane_seam((0, 1.375, 0), (0, 1, .10), (1, 0, 0), lambda P: arm_off(P)),
          mats.plane_seam((0, 0, -.006), (0, 0, 1), (0, 1, 0), lambda P: (np.abs(P[:, 0]) > .13) & (np.abs(P[:, 0]) < .2) & (P[:, 1] < 1.33)),
          mats.plane_seam((0, 0, 0), (1, 0, 0), (0, 1, 0), lambda P: (P[:, 2] < -.02) & (P[:, 1] < 1.375)),
          mats.plane_seam((0, 1.0, 0), (0, 1, 0), (1, 0, 1), lambda P: arm_off(P))]
for k, s in (('l', 1), ('r', -1)):
    jseams += [mats.limb_seam('upperarm_' + k, 'lowerarm_' + k, (0, -.4, -1)), mats.limb_seam('lowerarm_' + k, 'hand_' + k, (0, -.4, -1)),
               mats.ring_seam('upperarm_' + k, 'lowerarm_' + k, .10, .095), mats.ring_seam('lowerarm_' + k, 'hand_' + k, .82, .075)]
lseams = [mats.plane_seam((0, .975, 0), (0, 1, 0), (1, 0, 1)),
          mats.plane_seam((0, 0, 0), (1, 0, 0), (0, 1, 0), lambda P: (P[:, 1] > .82) & (P[:, 1] < .97))]
for k, s in (('l', 1), ('r', -1)):
    for a, c in (('thigh_', 'calf_'), ('calf_', 'foot_')):
        lseams += [mats.limb_seam(a + k, c + k, (s, 0, -.15), .13), mats.limb_seam(a + k, c + k, (-s, 0, -.25), .13)]
    lseams += [mats.ring_seam('thigh_' + k, 'calf_' + k, .80, .11)]
jtears = [(HEAD['lowerarm_r'] + [-.035, -.01, -.035], np.array([.022, .013, .022])), (np.array([.115, 1.12, .125]), np.array([.02, .009, .03]))]
ltears = [(HEAD['calf_l'] + [.0, .0, .075], np.array([.032, .016, .05])), (HEAD['thigh_r'] + [-.01, -.25, .09], np.array([.012, .03, .04]))]
boot_seams = []
for k in 'lr':
    ank, ball = HEAD['foot_' + k], HEAD['ball_' + k]
    boot_seams += [mats.plane_seam((0, 0, ball[2] + .025), (0, .35, 1), (1, 0, 0), lambda P, x=ank[0]: (np.abs(P[:, 0] - x) < .09) & (P[:, 1] < .12)),
                   mats.plane_seam((0, 0, ank[2] - .025), (0, -.15, 1), (0, 1, 0), lambda P, x=ank[0]: (np.abs(P[:, 0] - x) < .09) & (P[:, 1] < .2)),
                   mats.plane_seam((0, .222, 0), (0, 1, .15), (1, 0, 1), lambda P, x=ank[0]: np.abs(P[:, 0] - x) < .1)]

LOOKS = dict(
    jacket=mats.Fabric(C(82, 77, 52), C(60, 57, 40), C(130, 121, 88), .0034, .00022, .86, jseams, 1.0, jtears),
    legs=mats.Fabric(C(62, 60, 55), C(44, 43, 41), C(108, 101, 88), .0030, .00020, .85, lseams, 1.15, ltears),
    shirt=mats.Fabric(C(118, 104, 86), C(92, 80, 66), C(150, 138, 118), .0022, .00012, .93, (), .8, (), .6),
    scarf=mats.Fabric(C(104, 95, 74), C(68, 62, 50), C(142, 130, 104), .0045, .00045, .95, (), .7, (), .8),
    canvas=mats.Fabric(C(104, 86, 54), C(78, 64, 42), C(150, 132, 94), .0038, .00032, .84, (), .9, ((np.array([.12, 1.06, -.29]), np.array([.025, .012, .03])),), .8),
    web=mats.Fabric(C(44, 43, 37), C(30, 29, 26), C(92, 86, 70), .0042, .0005, .72, (), .5, (), .2),
    roll=mats.Fabric(C(70, 78, 70), C(50, 56, 52), C(112, 118, 104), .0050, .0004, .95, (), .8, (), 1.0),
    lace=mats.Fabric(C(58, 46, 32), C(40, 32, 24), C(104, 88, 62), .0028, .0004, .85, (), .8, (), 0),
    glove=mats.Leather(C(62, 46, 33), C(128, 104, 76), .56, [mats.limb_seam('hand_l', 'middle_01_l', (0, 1, 0)), mats.limb_seam('hand_r', 'middle_01_r', (0, 1, 0))], .4, .0045),
    boot=mats.Leather(C(92, 62, 38), C(160, 130, 92), .52, boot_seams, 1.0, .007),
    belt=mats.Leather(C(86, 54, 32), C(146, 112, 74), .5, (), .5, .006),
    brass=mats.Hard(C(116, 94, 56), C(176, 154, 104), .42, 1.0),
    steel=mats.Hard(C(74, 76, 76), C(168, 166, 160), .40, 1.0, .9),
    rubber=mats.Hard(C(30, 27, 24), C(74, 66, 54), .80, 0, .6),
    plastic=mats.Hard(C(34, 34, 33), C(88, 86, 80), .50, 0, .5),
    dial=mats.Hard(C(16, 18, 18), C(60, 66, 64), .12, 0, .15))

g = glb.GLB(SKEL)
atlases = {}
for x in L: atlases.setdefault(x['mat'], []).append(x)
for mat, items in atlases.items():
    size = SIZES[mat] // HALF
    boost = None
    if mat == 'skin_head': boost = [1.0 for _ in items]
    if mat == 'skin_head':
        # give the face more texels than the neck and scalp
        m = items[0]['m']
        isl = tex.islands(m)
        for faces in isl:
            c = np.mean([m.V[m.F[f]].mean(0) for f in faces], axis=0)
            k = 2.0 if (c[2] > H.C[2] + .045 and c[1] > b.chin[1] - .02) else (.75 if c[2] < H.C[2] else 1.0)
            for f in faces: m.UV[f] = m.UV[f] * k
        # keep islands' own relative scale
        boxes = [geo.Mesh(m.V, [m.F[f] for f in faces], [m.UV[f] for f in faces]) for faces in isl]
        tex.pack_scaled(boxes, size)
        for bx, faces in zip(boxes, isl):
            for j, f in enumerate(faces): m.UV[f] = bx.UV[j]
    else:
        tex.pack([x['m'] for x in items], size, boost)
    bake = tex.Bake(size, [(x['m'], i, x['ao']) for i, x in enumerate(items)], ('_lips', '_face', '_ears', '_eyelids', '_fingernails'))
    log(mat, 'baking', size, 'texel %.2f mm' % (bake.texel * 1000))
    col = np.zeros((len(bake.P), 3), np.float32); orm = np.zeros((len(bake.P), 3), np.float32)
    hrm = np.zeros((len(bake.P), 3), np.float32) + [0, 0, 1]
    orm[:, 0] = .25 + .75 * bake.ao
    e = max(bake.texel, .0004)
    looks = [x['look'] for x in items]
    for name in dict.fromkeys(looks):
        sel = np.isin(bake.pid, [i for i, l in enumerate(looks) if l == name])
        if not sel.any(): continue
        P, T, Bt = bake.P[sel], bake.T[sel], bake.B[sel]
        if name in ('skin', 'hand'):
            sub = tex.View(bake, sel)
            S = mats.Skin(b, H, sub, face=name == 'skin')
            c, r, third = S.paint()
            hf = S.height
        elif name == 'teeth':
            tip = np.abs(P[:, 1] - (b.mouth[1]))
            c = mats.mix(np.tile(C(188, 172, 134), (len(P), 1)), C(150, 120, 78), mats.smoothstep(.45, .7, mats.fbm(P, 260, 3, 95)))
            c = mats.mix(c, C(128, 62, 60), mats.smoothstep(.007, .0095, tip))
            c = c * (.7 + .3 * bake.ao[sel])[:, None]
            r = np.full(len(P), .28); third = np.zeros(len(P)); hf = lambda Q: mats.vnoise(Q, 700, 96) * .0001
        else:
            look = LOOKS[name]
            c, r, third = look.paint(bake, sel)
            edge = bake.edge[sel]
            hf = lambda Q, look=look, edge=edge: look.height(Q, edge)
        col[sel] = c; orm[sel, 1] = r; orm[sel, 2] = third
        h0 = hf(P); hx = hf(P + T * e); hy = hf(P + Bt * e)
        n = np.c_[-(hx - h0) / e, -(hy - h0) / e, np.ones(len(P))]
        hrm[sel] = n / np.linalg.norm(n, axis=1, keepdims=True)
    skin = mat.startswith('skin')
    imgs = dict(base=bake.image(col), normal=bake.image(hrm * .5 + .5), orm=bake.image(orm))
    if mat in ('skin_hands', 'cloth_under', 'metal_hw', 'rubber_sole', 'plastic_dark', 'teeth'): pass
    elif size > 1024:
        from PIL import Image
        imgs['orm'] = np.asarray(Image.fromarray(imgs['orm']).resize((size // 2, size // 2), Image.LANCZOS))
    metal = 1.0 if mat == 'metal_hw' else 0.0
    g.material(mat, rough=1.0, metal=metal, **imgs, extras=dict(sssThickness='metallicRoughnessTexture.b') if skin else None,
               double=mat in ('cloth_jacket',))
    log(mat, 'done')

g.material('eye', rough=.22, base=mats.eye_texture(512 // HALF))
g.material('cornea', color=(1, 1, 1, .045), rough=.02, alpha='BLEND')
atlas = mats.strand_atlas(1024 // HALF)
g.material('hair', rough=.62, base=atlas, alpha='MASK', double=True)
g.material('hair_lash', rough=.5, base=mats.lash_texture(), alpha='MASK', double=True)

tri = 0
def emit(name, m, mat, morphs=()):
    global tri
    n = g.mesh(name, mat, m, morphs); tri += n
    return n
for x in L: emit(x['name'], x['m'], x['mat'], x['morphs'])
emit('head_eyes', eyes, 'eye'); emit('head_cornea', cornea, 'cornea')
emit('head_lashes', lashes, 'hair_lash', ('blink_l', 'blink_r', 'squint'))
emit('head_brows', brows, 'hair', ('brow_down', 'squint'))
emit('head_hair', hair, 'hair'); emit('head_beard', beard, 'hair', ('mouth_open',))
os.makedirs(ASSETS, exist_ok=True)
g.save(ASSETS + '/character.glb')
log('triangles', tri, 'size %.1f MB' % (os.path.getsize(ASSETS + '/character.glb') / 1e6))
assert tri <= 220000

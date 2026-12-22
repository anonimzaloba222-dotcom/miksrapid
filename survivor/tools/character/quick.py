import sys, time, numpy as np, shutil
from body import Body, SKEL
import clothes, glb, base, head, gear
t = time.time(); b = Body()
g = glb.GLB(SKEL)
REN = {'jacket': 'cloth_jacket', 'legs': 'cloth_legs', 'shirt': 'cloth_shirt', 'glove': 'leather_glove', 'canvas': 'cloth_canvas', 'web': 'cloth_web', 'leather': 'leather_brown', 'metal': 'metal_hw', 'rubber': 'rubber_sole', 'plastic': 'plastic_dark', 'scarf': 'cloth_scarf', 'roll': 'cloth_roll'}
cols = dict(skin=(.45, .27, .19, .7), cloth_jacket=(.09, .08, .05, .85), cloth_legs=(.06, .06, .065, .85), cloth_shirt=(.2, .16, .12, .9), leather_glove=(.05, .035, .025, .6),
    cloth_canvas=(.12, .1, .06, .9), cloth_web=(.03, .03, .028, .8), leather_brown=(.08, .045, .02, .55), metal_hw=(.3, .28, .25, .4), rubber_sole=(.015, .015, .015, .8),
    plastic_dark=(.02, .02, .02, .5), eye=(.7, .65, .6, .3), teeth=(.6, .5, .35, .4), hair=(.035, .022, .014, .6), cloth_scarf=(.13, .12, .1, .95), cloth_roll=(.09, .1, .09, .95))
for k, c in cols.items(): g.material(k, (*c[:3], 1), c[3], 1.0 if k.startswith('metal') else 0, double=k == 'hair')
g.material('cornea', (1, 1, 1, .06), .02, alpha='BLEND')
tri = 0
def add(n, k, m, morphs=()):
    global tri
    c = g.mesh(n, REN.get(k, k), m, morphs); tri += c; print(n, c)
sk = b.skin_head(); H = head.Head(b, sk)
add('head_skin', 'skin', sk, ['mouth_open']); add('fingers', 'skin', b.skin_fingers())
ey, co, _ = head.eyes(b); add('head_eyes', 'eye', ey); add('head_cornea', 'cornea', co)
add('head_teeth', 'teeth', head.teeth(b))
add('head_lashes', 'hair', head.lashes(b)); add('head_brows', 'hair', H.brows()); add('head_hair', 'hair', H.hair()); add('head_beard', 'hair', H.beard())
jk = clothes.jacket(b); lg = clothes.trousers(b); gl = clothes.gloves(b)
add('jacket', 'jacket', jk); add('trousers', 'legs', lg); add('shirt', 'shirt', clothes.shirt(b)); add('gloves', 'glove', gl)
bt = gear.boots(b); add('boots', 'leather', bt['leather']); add('soles', 'rubber', bt['sole']); add('laces', 'web', bt['laces']); add('eyelets', 'metal', bt['metal'])
pj, pl, pm, zp = gear.pockets(jk, lg); add('jpockets', 'jacket', pj); add('lpockets', 'legs', pl); add('snaps', 'metal', pm); add('zipper', 'web', zp)
add('scarf', 'scarf', gear.scarf(b, jk))
eq, w = gear.equipment(b, jk, lg)
for n, k in (('canvas', 'canvas'), ('webbing', 'web'), ('leather', 'leather'), ('metal', 'metal'), ('plastic', 'plastic'), ('roll', 'roll')): add('gear_' + n, k, eq[n])
band, case, face = gear.watch(*w, jk, gl); add('watch_band', 'leather', band); add('watch_case', 'metal', case); add('watch_face', 'plastic', face)
g.save('../../assets/character.glb')
print('tris', tri, time.time() - t)

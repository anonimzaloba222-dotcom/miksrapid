"""Procedural texture painting. Every look is a function of 3D position, so there are no UV seams."""
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree
import geo
from geo import fbm, vnoise, smoothstep
from body import HEAD

def C(r, g, b): return np.array([r, g, b], np.float32) / 255
def mix(a, b, t):
    t = np.clip(t, 0, 1)
    return a + (b - a) * t[:, None]
def gauss(P, c, r):
    r = np.asarray(r, float)
    return np.exp(-(((P - np.asarray(c, float)) / r) ** 2).sum(1))
def sx(c, s): return np.array([c[0] * s, c[1], c[2]])

def poly_dist(P, pts):
    """distance to a polyline and arc length of the nearest point"""
    pts = np.asarray(pts, float)
    best = np.full(len(P), 1e9); along = np.zeros(len(P)); acc = 0
    for a, b in zip(pts[:-1], pts[1:]):
        d = b - a; L = np.linalg.norm(d)
        t = np.clip((P - a) @ d / (L * L), 0, 1)
        dist = np.linalg.norm(P - a - t[:, None] * d, axis=1)
        m = dist < best
        best[m] = dist[m]; along[m] = acc + t[m] * L; acc += L
    return best, along

def speckle(P, freq, thresh, seed, soft=.06):
    return smoothstep(thresh, thresh + soft, vnoise(P, freq, seed))

# ------------------------------------------------------------------ skin
class Skin:
    def __init__(s, body, head, b, face=True):
        s.body, s.head, s.b, s.face = body, head, b, face
        P = b.P
        e = body.eye; m = body.mouth; n = body.nose
        s.e, s.m, s.n = e, m, n
        if not face: return
        def surf(x, y):
            p = head.ray_front(x, y)
            return p if p is not None else np.array([x, y, n[2] - .05])
        el, er = e['l'], e['r']
        # scars: one across the right cheek, one through the left brow, a small one on the chin
        s.scars = [[surf(-.052, el[1] - .028), surf(-.043, el[1] - .040), surf(-.036, el[1] - .057), surf(-.031, el[1] - .064)],
                   [surf(el[0] + .010, el[1] + .034), surf(el[0] + .015, el[1] + .018), surf(el[0] + .017, el[1] + .010)],
                   [surf(.006, body.chin[1] + .022), surf(.019, body.chin[1] + .017)]]
        # expression lines
        s.lines = []
        for k in (1, -1):
            ex = e['l'][0] * k
            s.lines.append((.7, .0016, [surf(k * .019, n[1] + .002), surf(k * .030, m[1] + .009), surf(k * .033, m[1] - .004)]))   # nasolabial
            s.lines.append((.55, .0012, [surf(ex - k * .013, el[1] - .013), surf(ex, el[1] - .0175), surf(ex + k * .015, el[1] - .012)]))  # under eye
            for j, dy in enumerate((.006, -.002, -.009)):
                s.lines.append((.45, .0007, [surf(ex + k * .021, el[1] + dy * .4), surf(ex + k * .034, el[1] + dy * 1.3)]))     # crow's feet
            s.lines.append((.5, .0009, [surf(k * .006, el[1] + .010), surf(k * .008, el[1] + .030)]))                            # frown
        for j, (dy, amp) in enumerate(((.043, .8), (.056, 1.0), (.068, .6))):
            xs = np.linspace(-.05, .048, 9)
            s.lines.append((amp * .5, .0009, [surf(x, el[1] + dy + .0022 * np.sin(x * 90 + j * 2)) for x in xs]))

    def height(s, P):
        h = (vnoise(P, 1100, 3) - .5) * .00008 + (vnoise(P, 520, 4) - .5) * .0001 + (fbm(P, 160, 3, 5) - .5) * .00025
        pore = smoothstep(.66, .8, vnoise(P, 780, 6))
        h -= pore * .00008
        if not s.face:
            return h - .0005 * smoothstep(.06, .0, np.abs(fbm(P, 130, 2, 61) - .5))
        for amp, w, pts in s.lines:
            d, _ = poly_dist(P, pts)
            h -= .00042 * amp * np.exp(-(d / w) ** 2) - .00012 * amp * np.exp(-((d - 1.8 * w) / w) ** 2)
        for sc in s.scars:
            d, a = poly_dist(P, sc)
            h += .00025 * np.exp(-(d / .0013) ** 2) - .0002 * np.exp(-((d - .0028) / .001) ** 2)
        lips = s.lipmask
        h += lips * (np.abs(np.sin(P[:, 0] * 2400 + 3 * vnoise(P, 300, 8))) - .5) * .00022
        h += s.beard * speckle(P, 1500, .64, 9) * .00022
        h += s.drops * .00035
        return h

    def paint(s):
        b, P, N = s.b, s.b.P, s.b.N
        body = s.body; e, m, n = s.e, s.m, s.n
        col = np.tile(C(170, 130, 108), (len(P), 1))
        col = mix(col, C(150, 108, 88), smoothstep(.40, .68, fbm(P, 34, 4, 1)))
        col = mix(col, C(188, 134, 112), smoothstep(.55, .72, fbm(P, 90, 3, 2)))
        col = mix(col, C(150, 94, 84), smoothstep(.55, .75, fbm(P, 210, 2, 7)) * .4)     # capillary mottling
        col = mix(col, C(128, 92, 70), speckle(P, 420, .82, 12) * .4)                       # freckles / sun spots
        col = mix(col, C(120, 80, 66), speckle(P, 900, .72, 13) * .30)                      # pores
        s.lipmask = np.zeros(len(P)); s.beard = np.zeros(len(P)); s.drops = np.zeros(len(P))
        rough = .50 + .12 * (fbm(P, 60, 3, 14) - .5) * 2
        thick = np.full(len(P), .85)
        if s.face:
            el, er = e['l'], e['r']
            lips = smoothstep(.3, .7, b.A['_lips']); s.lipmask = lips
            red = gauss(P, n + [0, .002, -.008], (.020, .018, .03)) * .8
            for k in (1, -1):
                red += gauss(P, (k * .048, el[1] - .036, n[2] - .045), (.022, .018, .04)) * .65
            red += smoothstep(.3, .9, b.A['_ears']) * .45
            col = mix(col, C(166, 98, 86), red * (.45 + .5 * fbm(P, 130, 3, 15)))
            forehead = gauss(P, (0, el[1] + .05, n[2] - .04), (.05, .03, .06))
            col = mix(col, C(176, 128, 94), forehead * .5)
            for k, eye in (('l', el), ('r', er)):
                col = mix(col, C(120, 80, 78), gauss(P, eye + [0, -.013, .008], (.017, .0065, .03)) * .75)
                col = mix(col, C(138, 92, 82), gauss(P, eye + [0, .009, .008], (.018, .007, .03)) * .55)
                col = mix(col, C(170, 92, 84), gauss(P, eye + [0, -.0062, .012], (.014, .0022, .02)) * .8)   # waterline
            col = mix(col, C(146, 86, 78), lips * .92)
            col = mix(col, C(98, 56, 52), lips * np.exp(-((P[:, 1] - m[1]) / .0022) ** 2))
            col = mix(col, C(168, 116, 104), lips * speckle(P, 420, .66, 16) * .5)          # chapped
            # beard shadow and stubble
            beard = s.head.beard_mask(P) * (1 - lips); s.beard = beard
            neck = smoothstep(body.chin[1] + .004, body.chin[1] - .01, P[:, 1]) * smoothstep(body.chin[1] - .05, body.chin[1] - .015, P[:, 1]) * smoothstep(.0, .04, P[:, 2])
            beard = np.clip(beard + neck * .35, 0, 1)
            col = mix(col, C(104, 86, 76), beard * (.38 + .25 * fbm(P, 110, 3, 17)))
            dots = speckle(P, 1150, .66, 9, .1) * beard * (1 - lips)
            col = mix(col, C(52, 40, 32), dots * .7)
            col = mix(col, C(150, 140, 128), speckle(P, 900, .80, 18) * beard * .6)
            # scalp under the hair
            scalp = smoothstep(-.012, .012, s.head.hairline(P)) * (1 - smoothstep(.2, .6, b.A['_ears']))
            col = mix(col, C(58, 44, 36), scalp * (.55 + .35 * speckle(P, 700, .45, 19, .2)))
            brow = 0
            for k, eye in ((1, el), (-1, er)):
                t = np.clip((P[:, 0] - eye[0]) * k / .046 + .41, 0, 1)
                by = eye[1] + .0175 + .0052 * np.sin(np.pi * np.minimum(t * 1.15, 1) * .8) - .003 * t * t
                brow = brow + np.exp(-((P[:, 1] - by) / .0036) ** 2 - ((P[:, 0] - eye[0] - k * .004) / .022) ** 4) * (P[:, 2] > eye[2] - .03)
            col = mix(col, C(74, 54, 42), brow * (.45 + .4 * speckle(P, 800, .5, 20, .2)))
            for amp, w, pts in s.lines:
                d, _ = poly_dist(P, pts)
                col = mix(col, C(118, 74, 62), np.exp(-(d / (w * .8)) ** 2) * amp * .5)
            for i, sc in enumerate(s.scars):
                d, a = poly_dist(P, sc)
                core = np.exp(-(d / .0011) ** 2) * (.6 + .6 * vnoise(P, 400, 21))
                col = mix(col, C(156, 98, 90), np.exp(-(d / .0024) ** 2) * .35)
                col = mix(col, C(190, 144, 130), core * .6)
                rough = np.where(core > .4, .38, rough)
            # a few moles
            for mole, r in (((-.028, m[1] + .010, n[2] - .03), .0016), ((.045, el[1] - .052, n[2] - .05), .0022), ((.02, el[1] + .05, n[2] - .02), .0014)):
                p = s.head.ray_front(mole[0], mole[1])
                if p is not None: col = mix(col, C(86, 52, 40), np.exp(-(np.linalg.norm(P - p, axis=1) / r) ** 4))
            col = mix(col, C(60, 36, 30), smoothstep(.3, .8, gauss(P, (0, m[1], m[2] - .02), (.02, .0016, .012))))
            # inside of the mouth and nostrils
            inner = np.clip((b.N[:, 2] < .1) * gauss(P, m + [0, 0, -.022], (.022, .011, .018)) * 2, 0, 1)
            col = mix(col, C(92, 34, 34), inner)
            for k in (1, -1):
                col = mix(col, C(70, 34, 30), gauss(P, n + [k * .010, -.012, -.016], (.0045, .003, .007)))
            tz = np.clip(forehead + gauss(P, n, (.012, .024, .03)) + gauss(P, (0, el[1] + .005, n[2] - .03), (.008, .02, .03)), 0, 1)
            rough = rough - .10 * tz * (.5 + fbm(P, 45, 3, 22))
            rough = np.where(lips > .5, .34, rough)
            s.drops = smoothstep(.83, .9, vnoise(P, 430, 23)) * np.clip(forehead * 1.6 + gauss(P, n + [0, .01, -.01], (.014, .012, .02)) - .25, 0, 1)
            rough = rough - .25 * s.drops
            thick = thick - .65 * smoothstep(.2, .7, b.A['_ears']) - .45 * gauss(P, n, (.02, .012, .015)) - .25 * lips
        if not s.face:
            nail = smoothstep(.25, .6, b.A['_fingernails'])
            col = mix(col, C(178, 128, 116), nail * .8)
            rough = np.where(nail > .5, .3, rough)
            col = mix(col, C(70, 50, 38), smoothstep(.05, .3, b.A['_fingernails']) * (1 - nail) * .8)
        # grime
        dirt = smoothstep(.52, .74, fbm(P, 22, 5, 31))
        grain = speckle(P, 620, .55, 32, .25)
        col = mix(col, C(82, 62, 46), dirt * (.18 + .3 * grain))
        smear = smoothstep(.56, .66, fbm(P * [1, 3.0, 1], 26, 4, 33))
        col = mix(col, C(70, 52, 40), smear * .16 * (1 - .6 * s.lipmask))
        rough = rough + .18 * dirt
        ao = b.ao
        col = col * (.62 + .38 * ao)[:, None] * mix(np.ones_like(col), C(255, 205, 190), (1 - ao) * .8)
        return col, np.clip(rough, .08, 1), np.clip(thick, 0, 1)

# ------------------------------------------------------------------ cloth, leather, gear
def stitches(d, along, offset=.0, pitch=.0046, width=.00075):
    line = np.exp(-((d - offset) / width) ** 2)
    dash = smoothstep(.18, .35, np.abs(((along / pitch) % 1) - .5) * 2)
    return line * (1 - dash * .0) * smoothstep(.1, .3, 1 - np.abs(((along / pitch) % 1) * 2 - 1))

def weave(P, period, twill=True):
    k = np.pi / period
    u = P[:, 0] + P[:, 2] * .8; v = P[:, 1] + P[:, 2] * .35
    if twill:
        return .5 + .5 * np.sin((u + v) * 2 * k * 1.0) * np.sin((u - v) * k * .5 + 1)
    return .5 + .5 * np.sin(u * 2 * k) * np.sin(v * 2 * k)

class Fabric:
    """one garment look. seams: list of (dist_fn(P)->(d, along))"""
    def __init__(s, base, var, light, weave_p=.0026, weave_amp=.00018, rough=.88, seams=(), dirt=1.0, tears=(), crease=1.0):
        s.__dict__.update(base=base, var=var, light=light, wp=weave_p, wa=weave_amp, r=rough, seams=seams, dirt=dirt, tears=tears, crease=crease)

    def seam_data(s, P, edge=None):
        out = [f(P) for f in s.seams]
        return out

    def height(s, P, edge):
        h = (weave(P, s.wp) - .5) * s.wa * 2 + (vnoise(P, 650, 40) - .5) * s.wa
        h += ((fbm(P * [1, 2.6, 1], 55, 3, 41) - .5) * .0022 + (fbm(P, 130, 2, 42) - .5) * .0008) * s.crease
        for f in s.seams:
            d, a = f(P)
            h -= .0009 * np.exp(-(d / .0014) ** 2)
            h += .0007 * np.exp(-((np.abs(d) - .0035) / .0022) ** 2)
            h -= .0005 * stitches(np.abs(d), a, .0045)
            h += (np.sin(a * 2 * np.pi / .011 + 6 * vnoise(P, 60, 43))) * .00025 * np.exp(-(d / .008) ** 2)   # puckering
        h -= .0006 * stitches(edge, P[:, 0] + P[:, 1] + P[:, 2], .011)
        h -= .0007 * np.exp(-((edge - .016) / .0012) ** 2)
        for c, r in s.tears:
            d = np.linalg.norm((P - c) / r, axis=1) + (fbm(P, 140, 3, 44) - .5) * 1.3
            h -= .0022 * smoothstep(1.0, .8, d)
            h += smoothstep(1.35, 1.05, d) * smoothstep(.75, 1.0, d) * (vnoise(P * [1, 5, 1], 420, 45) - .3) * .0022
        return h

    def paint(s, b, sel):
        P, edge, ao = b.P[sel], b.edge[sel], b.ao[sel]
        col = np.tile(s.base, (len(P), 1))
        col = mix(col, s.var, smoothstep(.36, .66, fbm(P, 13, 5, 50)))
        col = mix(col, s.light, smoothstep(.56, .76, fbm(P * [1, 1.8, 1], 24, 4, 51)) * .55)        # faded, worn patches
        w = weave(P, s.wp)
        col = col * (1 + (w - .5) * .22 + (vnoise(P, 800, 52) - .5) * .28)[:, None]
        rough = np.full(len(P), s.r, np.float32)
        seam_m = np.zeros(len(P))
        for f in s.seams:
            d, a = f(P)
            col = col * (1 - .28 * np.exp(-(d / .0018) ** 2))[:, None]
            col = mix(col, s.light, np.exp(-((np.abs(d) - .0035) / .002) ** 2) * .4 * speckle(P, 140, .35, 53, .4))
            col = mix(col, C(150, 134, 100), stitches(np.abs(d), a, .0045) * .65)
            seam_m += np.exp(-(d / .006) ** 2)
        col = mix(col, C(150, 134, 100), stitches(edge, P[:, 0] + P[:, 1] + P[:, 2], .011) * .55)
        col = mix(col, s.light, smoothstep(.007, .001, edge) * speckle(P, 220, .42, 54, .3) * .8)   # frayed hems
        # grime: overall, rising mud near the ground, greasy patches, dried blood-brown spots
        g = smoothstep(.45, .75, fbm(P, 7, 5, 55)) * s.dirt
        col = mix(col, C(58, 47, 34), g * (.35 + .35 * speckle(P, 300, .45, 56, .3)))
        mud = smoothstep(.55, .12, P[:, 1] + (fbm(P, 30, 4, 57) - .5) * .28) * s.dirt
        col = mix(col, C(104, 84, 60), mud * (.35 + .5 * speckle(P, 170, .45, 58, .25)))
        grease = smoothstep(.66, .72, fbm(P, 19, 4, 59))
        col = mix(col, C(30, 24, 18), grease * .5 * s.dirt); rough -= .28 * grease
        col = mix(col, C(62, 30, 22), smoothstep(.70, .74, fbm(P, 27, 4, 60)) * .45 * s.dirt)
        col = mix(col, C(170, 156, 130), speckle(P, 520, .86, 61) * .35 * s.dirt)                  # dust flecks
        for c, r in s.tears:
            d = np.linalg.norm((P - c) / r, axis=1) + (fbm(P, 140, 3, 44) - .5) * 1.3
            col = mix(col, s.var * .28, smoothstep(1.0, .8, d))
            fr = smoothstep(1.35, 1.05, d) * smoothstep(.75, 1.0, d)
            col = mix(col, s.light * 1.25, fr * speckle(P * [1, 5, 1], 420, .48, 45, .2))
            col = mix(col, s.light, smoothstep(2.6, 1.0, d) * smoothstep(.9, 1.1, d) * .35)
        col = col * (.5 + .5 * ao)[:, None]
        return col, np.clip(rough, .25, 1), np.zeros(len(P))

class Leather:
    def __init__(s, base, scuff, rough=.55, seams=(), dirt=1.0, stitch=.0075):
        s.__dict__.update(base=base, scuff=scuff, r=rough, seams=seams, dirt=dirt, stitch=stitch)
    def height(s, P, edge):
        h = (vnoise(P, 620, 70) - .5) * .00025 + (vnoise(P, 250, 71) - .5) * .0003
        h -= .00025 * smoothstep(.05, .0, np.abs(fbm(P * [1, 3, 1], 40, 3, 72) - .5))
        for f in s.seams:
            d, a = f(P)
            h -= .0009 * np.exp(-(d / .0012) ** 2) + .0005 * stitches(np.abs(d), a, .0038)
        h -= .0006 * stitches(edge, P[:, 0] + P[:, 1] + P[:, 2], s.stitch)
        return h
    def paint(s, b, sel):
        P, N, edge, ao = b.P[sel], b.N[sel], b.edge[sel], b.ao[sel]
        col = np.tile(s.base, (len(P), 1))
        col = col * (.75 + .5 * fbm(P, 28, 4, 73))[:, None]
        rough = s.r + (fbm(P, 45, 3, 74) - .5) * .35
        sc = smoothstep(.54, .72, fbm(P, 38, 5, 75)) * (.4 + .6 * speckle(P, 210, .4, 76, .3))
        col = mix(col, s.scuff, sc * .75); rough += .25 * sc
        cr = smoothstep(.06, .0, np.abs(fbm(P * [1, 3, 1], 40, 3, 72) - .5))
        col = mix(col, s.base * .55, cr * .35)
        for f in s.seams:
            d, a = f(P)
            col = col * (1 - .4 * np.exp(-(d / .0016) ** 2))[:, None]
            col = mix(col, C(160, 138, 98), stitches(np.abs(d), a, .0038) * .7)
        col = mix(col, C(160, 138, 98), stitches(edge, P[:, 0] + P[:, 1] + P[:, 2], s.stitch) * .5)
        mud = np.clip(smoothstep(.13, .02, P[:, 1] + (fbm(P, 45, 4, 77) - .5) * .14) + smoothstep(.62, .75, fbm(P, 16, 4, 78)) * .5, 0, 1) * s.dirt
        col = mix(col, C(108, 90, 66), mud * (.45 + .5 * speckle(P, 260, .4, 79, .3)))
        rough += .3 * mud
        col = col * (.5 + .5 * ao)[:, None]
        return col, np.clip(rough, .25, 1), np.zeros(len(P))

class Hard:
    """painted / bare metal, rubber, plastic"""
    def __init__(s, base, worn, rough, metal=0.0, wear=.5):
        s.__dict__.update(base=base, worn=worn, r=rough, m=metal, wear=wear)
    def height(s, P, edge):
        return (vnoise(P, 420, 80) - .5) * .00012 - .0004 * smoothstep(.04, .0, np.abs(fbm(P * [3, 1, 2], 60, 3, 81) - .5))
    def paint(s, b, sel):
        P, ao = b.P[sel], b.ao[sel]
        col = np.tile(s.base, (len(P), 1)) * (.8 + .4 * fbm(P, 50, 4, 82))[:, None]
        wear = smoothstep(.55, .68, fbm(P, 85, 4, 83)) * s.wear
        scr = smoothstep(.04, .0, np.abs(fbm(P * [3, 1, 2], 60, 3, 81) - .5))
        col = mix(col, s.worn, np.clip(wear + scr * .6, 0, 1))
        rough = s.r + (fbm(P, 70, 3, 84) - .5) * .4 - .15 * wear
        dirt = smoothstep(.5, .72, fbm(P, 26, 4, 85))
        col = mix(col, C(72, 56, 38), dirt * .55); rough += .25 * dirt
        col = col * (.55 + .45 * ao)[:, None]
        metal = s.m * (1 - .7 * dirt)
        return col, np.clip(rough, .15, 1), np.clip(metal * np.ones(len(P)), 0, 1)

# ------------------------------------------------------------------ seam line builders (distance, arc length)
def plane_seam(point, normal, along, mask=None):
    n = np.asarray(normal, float); n /= np.linalg.norm(n)
    a = np.asarray(along, float); a /= np.linalg.norm(a)
    p = np.asarray(point, float)
    def f(P):
        d = (P - p) @ n
        if mask is not None: d = np.where(mask(P), d, 1.0)
        return d, (P - p) @ a
    return f
def limb_seam(a, b, angle_dir, mask_r=.11):
    """a seam running along a limb on the side facing angle_dir"""
    A, B = HEAD[a], HEAD[b]
    d = B - A; L = np.linalg.norm(d); d = d / L
    u = np.asarray(angle_dir, float); u = u - d * (u @ d); u /= np.linalg.norm(u); v = np.cross(d, u)
    def f(P):
        t = (P - A) @ d
        r = P - A - t[:, None] * d
        x, y = r @ u, r @ v
        dist = np.where((t > -.02) & (t < L + .02) & (x > 0) & (np.abs(y) < .03) & (x < mask_r), y, 1.0)
        return dist, t
    return f
def ring_seam(a, b, t01, radius=.1):
    A, B = HEAD[a], HEAD[b]
    d = B - A; L = np.linalg.norm(d); d = d / L
    def f(P):
        t = (P - A) @ d - t01 * L
        r = np.linalg.norm(P - A - ((P - A) @ d)[:, None] * d, axis=1)
        return np.where(r < radius, t, 1.0), P[:, 0] + P[:, 2]
    return f

# ------------------------------------------------------------------ eyes, teeth, hair cards
def eye_texture(n=512):
    y, x = np.mgrid[0:n, 0:n]
    u = (x + .5) / n * 2 - 1; v = 1 - (y + .5) / n * 2
    r = np.hypot(u, v); th = np.arctan2(v, u)
    P = np.stack([u, v, np.zeros_like(u)], -1).reshape(-1, 3)
    R = r.ravel(); TH = th.ravel()
    col = np.tile(C(196, 182, 170), (len(R), 1))
    col = mix(col, C(168, 118, 108), smoothstep(.5, .98, R))
    veins = smoothstep(.035, .0, np.abs(fbm(np.stack([np.cos(TH) * 2.5, np.sin(TH) * 2.5, R * 2.5], -1), 3.2, 4, 90) - .5))
    col = mix(col, C(150, 62, 54), veins * smoothstep(.55, .9, R) * .65)
    col = mix(col, C(188, 160, 130), smoothstep(.6, .75, fbm(P, 3, 3, 91)) * .4)
    ri = .475
    q = np.stack([np.cos(TH) * 9, np.sin(TH) * 9, R * 5], -1)
    fib = fbm(q, 2.2, 4, 92)
    iris = mix(np.tile(C(58, 62, 52), (len(R), 1)), C(128, 132, 112), smoothstep(.42, .68, fib))
    iris = mix(iris, C(128, 92, 46), smoothstep(ri * .72, ri * .36, R) * (.5 + fbm(q, 1.3, 2, 93)))
    iris = mix(iris, C(34, 36, 32), smoothstep(ri * .78, ri * .99, R))
    col = mix(col, iris, smoothstep(ri + .02, ri - .02, R))
    col = mix(col, C(6, 5, 5), smoothstep(.185, .160, R))
    return (np.clip(col.reshape(n, n, 3), 0, 1) * 255).astype(np.uint8)

def strand_atlas(n=1024, seed=3):
    """8 columns: 0-5 long locks, 6-7 short sparse hairs; root at the bottom"""
    rng = np.random.default_rng(seed)
    S = 2
    img = Image.new('RGBA', (n * S, n * S), (52, 38, 28, 0))
    d = ImageDraw.Draw(img)
    cw = n * S / 8
    for col in range(8):
        short = col >= 6
        count = 16 if short else 110
        for i in range(count):
            spread = .42 if short else .46
            x0 = cw * (col + .5 + np.clip(rng.normal(0, .2), -spread, spread))
            length = rng.uniform(.55, 1.0) if short else min(1.0, rng.beta(3, 1.3) * 1.05)
            v0 = 0 if (short or i < 80) else rng.uniform(0, .35)
            bend = rng.normal(0, cw * .10); wav = rng.uniform(0, cw * .045); ph = rng.uniform(0, 6)
            grey = rng.random() < (.07 if not short else .15)
            shade = rng.uniform(.6, 1.45)
            c = np.array((118, 110, 100) if grey else (44, 32, 23)) * shade
            pts = []
            for k in range(15):
                t = v0 + (length - v0) * k / 14
                x = x0 + bend * t * t + wav * np.sin(t * 9 + ph) + (cw * (col + .5) - x0) * .35 * t * t
                x = min(max(x, cw * col + 4), cw * (col + 1) - 4)
                pts.append((x, n * S * (1 - t)))
            wmax = rng.uniform(2.4, 4.2) if not short else rng.uniform(2.5, 4.5)
            for k in range(14):
                w = max(1, int(round(wmax * (1 - (k / 14) ** 2.2))))
                lift = .85 + .3 * (k / 14)
                d.line([pts[k], pts[k + 1]], fill=(*[int(min(255, v * lift)) for v in c], 255), width=w)
    img = img.resize((n, n), Image.LANCZOS)
    a = np.array(img)
    a[..., 3] = np.clip(a[..., 3].astype(float) * 1.25, 0, 255)
    return a

def lash_texture(w=512, h=128, seed=8):
    rng = np.random.default_rng(seed)
    S = 3
    img = Image.new('RGBA', (w * S, h * S), (30, 20, 16, 0))
    d = ImageDraw.Draw(img)
    for i in range(150):
        x = rng.uniform(.02, .98) * w * S
        L = rng.uniform(.45, .92) * h * S * (.55 + .45 * np.sin(np.pi * x / (w * S)))
        bend = rng.normal(0, w * S * .012) + (x / (w * S) - .5) * w * S * .08
        pts = [(x + bend * (k / 6) ** 2, h * S * (1 - k / 6 * L / (h * S))) for k in range(7)]
        for k in range(6):
            d.line([pts[k], pts[k + 1]], fill=(32, 22, 17, 255), width=max(1, int(round(4.5 * (1 - k / 7)))))
    d.rectangle([0, h * S - 3 * S, w * S, h * S], fill=(48, 30, 24, 200))
    return np.array(img.resize((w, h), Image.LANCZOS))

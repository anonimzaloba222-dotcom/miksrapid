"""Geometry accumulator and procedural primitives (Blender space, metres).

Everything is accumulated into buckets keyed by (material, flags, smooth) and
turned into one mesh object per bucket at the end.
"""
import math
import random
import bpy
from mathutils import Vector, Matrix, noise

V = Vector
UP = V((0, 0, 1))


def xform(pos=(0, 0, 0), rz=0.0, rx=0.0, ry=0.0):
    return (Matrix.Translation(V(pos)) @ Matrix.Rotation(rz, 4, 'Z')
            @ Matrix.Rotation(ry, 4, 'Y') @ Matrix.Rotation(rx, 4, 'X'))


def fbm(x, y, z=0.0, oct=4):
    return noise.fractal((x, y, z), 1.0, 2.0, oct)


class Builder:
    def __init__(self):
        self.b = {}

    def add(self, mat, verts, faces, m=None, smooth=False, uvs=None, **flags):
        key = (mat, tuple(sorted(flags.items())), smooth)
        vs, fs, us = self.b.setdefault(key, ([], [], []))
        n = len(vs)
        if m is None:
            vs.extend(tuple(v) for v in verts)
        else:
            vs.extend(tuple(m @ V(v)) for v in verts)
        fs.extend(tuple(i + n for i in f) for f in faces)
        if uvs is not None:
            us.extend(uvs)

    def tri_count(self):
        return sum(sum(len(f) - 2 for f in fs) for _, fs, _ in self.b.values())

    def realise(self):
        mats = {}
        for i, (key, (vs, fs, us)) in enumerate(sorted(self.b.items(), key=lambda kv: str(kv[0]))):
            mat, flags, smooth = key
            me = bpy.data.meshes.new(f"m{i:03d}_{mat}")
            me.from_pydata(vs, [], fs)
            me.update()
            if smooth:
                me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
            if mat not in mats:
                mats[mat] = bpy.data.materials.get(mat) or bpy.data.materials.new(mat)
            me.materials.append(mats[mat])
            ob = bpy.data.objects.new(me.name, me)
            for k, v in flags:
                ob[k] = v
            if us:
                layer = me.uv_layers.new(name="uv0")
                flat = [c for uv in us for c in uv]
                layer.data.foreach_set("uv", flat)
                ob["keep_uv"] = True
            bpy.context.scene.collection.objects.link(ob)

    # ------------------------------------------------------------------ prims
    def quad(self, mat, a, b, c, d, **kw):
        self.add(mat, [a, b, c, d], [(0, 1, 2, 3)], **kw)

    def box(self, mat, lo, hi, m=None, skip="", **kw):
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        f = {"b": (0, 3, 2, 1), "t": (4, 5, 6, 7), "s": (0, 1, 5, 4),
             "n": (2, 3, 7, 6), "e": (1, 2, 6, 5), "w": (3, 0, 4, 7)}
        self.add(mat, v, [q for k, q in f.items() if k not in skip], m=m, **kw)

    def bbox(self, mat, size, m, bev=0.008, jit=0.0, rng=None, **kw):
        """Chamfered box centred at origin of m (44 tris), optional corner jitter."""
        hx, hy, hz = (s / 2 for s in size)
        b = min(bev, hx * .45, hy * .45, hz * .45)
        verts, idx = [], {}
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    j = V((0, 0, 0))
                    if jit and rng:
                        j = V((rng.uniform(-jit, jit), rng.uniform(-jit, jit), rng.uniform(-jit, jit)))
                    c = V((sx * hx, sy * hy, sz * hz)) + j
                    for ax, off in enumerate((V((0, sy * b, sz * b)), V((sx * b, 0, sz * b)), V((sx * b, sy * b, 0)))):
                        idx[(sx, sy, sz, ax)] = len(verts)
                        verts.append(c - off)
        faces = []

        def face(keys, n):
            p = [verts[idx[k]] for k in keys]
            nn = (p[1] - p[0]).cross(p[2] - p[0])
            f = [idx[k] for k in keys]
            if nn.dot(n) < 0:
                f.reverse()
            faces.append(tuple(f))
        for ax in range(3):
            o = [i for i in range(3) if i != ax]
            for s in (-1, 1):
                keys = []
                for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    k = [0, 0, 0]
                    k[ax], k[o[0]], k[o[1]] = s, a, c
                    keys.append((*k, ax))
                n = V((0, 0, 0))
                n[ax] = s
                face(keys, n)
        for ax in range(3):  # edges parallel to ax
            o = [i for i in range(3) if i != ax]
            for a in (-1, 1):
                for c in (-1, 1):
                    k0, k1 = [0, 0, 0], [0, 0, 0]
                    k0[ax], k1[ax] = -1, 1
                    for k in (k0, k1):
                        k[o[0]], k[o[1]] = a, c
                    n = V((0, 0, 0))
                    n[o[0]], n[o[1]] = a, c
                    face([(*k0, o[0]), (*k1, o[0]), (*k1, o[1]), (*k0, o[1])], n)
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    face([(sx, sy, sz, 0), (sx, sy, sz, 1), (sx, sy, sz, 2)], V((sx, sy, sz)))
        self.add(mat, verts, faces, m=m, **kw)

    def lathe(self, mat, profile, m=None, seg=12, smooth=True, caps=True, **kw):
        """profile: list of (radius, z) bottom to top."""
        verts, faces = [], []
        for r, z in profile:
            for i in range(seg):
                a = 2 * math.pi * i / seg
                verts.append((r * math.cos(a), r * math.sin(a), z))
        for k in range(len(profile) - 1):
            for i in range(seg):
                j = (i + 1) % seg
                faces.append((k * seg + i, k * seg + j, (k + 1) * seg + j, (k + 1) * seg + i))
        if caps:
            if profile[0][0] > 1e-4:
                faces.append(tuple(range(seg - 1, -1, -1)))
            if profile[-1][0] > 1e-4:
                base = (len(profile) - 1) * seg
                faces.append(tuple(range(base, base + seg)))
        self.add(mat, verts, faces, m=m, smooth=smooth, **kw)

    def tube(self, mat, pts, r, seg=8, m=None, smooth=True, caps=True, **kw):
        pts = [V(p) for p in pts]
        verts, faces = [], []
        prev = None
        for k, p in enumerate(pts):
            d = (pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]).normalized()
            if prev is None:
                u = d.orthogonal().normalized()
            else:
                u = prev - d * prev.dot(d)
                u = u.normalized() if u.length > 1e-5 else d.orthogonal().normalized()
            prev = u
            w = d.cross(u)
            rr = r[k] if isinstance(r, (list, tuple)) else r
            for i in range(seg):
                a = 2 * math.pi * i / seg
                verts.append(p + (u * math.cos(a) + w * math.sin(a)) * rr)
        for k in range(len(pts) - 1):
            for i in range(seg):
                j = (i + 1) % seg
                faces.append((k * seg + i, k * seg + j, (k + 1) * seg + j, (k + 1) * seg + i))
        if caps:
            faces.append(tuple(range(seg - 1, -1, -1)))
            base = (len(pts) - 1) * seg
            faces.append(tuple(range(base, base + seg)))
        self.add(mat, verts, faces, m=m, smooth=smooth, **kw)

    def grid(self, mat, nx, ny, fn, m=None, smooth=True, thick=0.0, flip=False, **kw):
        """Surface fn(u,v)->point for u,v in [0,1]. Normal = du x dv. thick>0 closes a shell downward."""
        verts = [V(fn(i / nx, j / ny)) for j in range(ny + 1) for i in range(nx + 1)]
        faces = []
        w = nx + 1
        for j in range(ny):
            for i in range(nx):
                f = (j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i)
                faces.append(f[::-1] if flip else f)
        if thick:
            n = len(verts)
            verts += [v - V((0, 0, thick)) for v in verts]
            faces += [tuple(i + n for i in f[::-1]) for f in faces]
            ring = ([i for i in range(nx)] + [nx + j * w for j in range(ny)]
                    + [ny * w + nx - i for i in range(nx)] + [(ny - j) * w for j in range(ny)])
            for a, b in zip(ring, ring[1:] + ring[:1]):
                faces.append((b, a, a + n, b + n) if not flip else (a, b, b + n, a + n))
        self.add(mat, verts, faces, m=m, smooth=smooth, **kw)

    def chunk(self, mat, size, pos, rng, rz=None, tilt=0.5, **kw):
        """Irregular broken lump (12 tris): jittered box."""
        sx, sy, sz = (s / 2 for s in size)
        j = min(sx, sy, sz) * 0.7
        v = []
        for z in (-sz, sz):
            for x, y in ((-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy)):
                v.append((x + rng.uniform(-j, j), y + rng.uniform(-j, j), z + rng.uniform(-j, j) * .7))
        f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7)]
        m = xform(pos, rng.uniform(0, 6.3) if rz is None else rz,
                  rng.uniform(-tilt, tilt), rng.uniform(-tilt, tilt))
        self.add(mat, v, f, m=m, **kw)

    def card(self, mat, pos, size, normal, spin, uv=((0, 0), (1, 0), (1, 1), (0, 1)), bend=0.15, **kw):
        """Slightly folded textured card (4 tris), used for foliage."""
        n = V(normal).normalized()
        u = n.orthogonal().normalized()
        u.rotate(Matrix.Rotation(spin, 3, n))
        w = n.cross(u)
        p = V(pos)
        h = size / 2
        lift = n * size * bend
        vs = [p - u * h - w * h + lift, p - w * h, p + u * h - w * h + lift,
              p - u * h + w * h + lift, p + w * h, p + u * h + w * h + lift]
        u0, v0, u1, v1 = uv[0][0], uv[0][1], uv[2][0], uv[2][1]
        um = (u0 + u1) / 2
        uvs = [(u0, v0), (um, v0), (um, v1), (u0, v1), (um, v0), (u1, v0), (u1, v1), (um, v1)]
        self.add(mat, vs, [(0, 1, 4, 3), (1, 2, 5, 4)], uvs=uvs, cutout=True, no_lightmap_detail=True, **kw)

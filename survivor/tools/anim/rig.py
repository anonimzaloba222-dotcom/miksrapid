"""Target skeleton (assets/skeleton.json), forward kinematics and small rotation helpers."""
import json, os
import numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

def norm(v):
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)

def axis_angle(axis, ang):
    """axis (...,3), ang (...) radians -> (...,3,3)"""
    a = norm(np.asarray(axis, float)); ang = np.asarray(ang, float)
    a, _ = np.broadcast_arrays(a, ang[..., None])
    x, y, z = a[..., 0], a[..., 1], a[..., 2]; o = np.zeros_like(x)
    K = np.stack([o, -z, y, z, o, -x, -y, x, o], -1).reshape(x.shape + (3, 3))
    s = np.sin(ang)[..., None, None]; c = np.cos(ang)[..., None, None]
    return np.eye(3) + s * K + (1 - c) * (K @ K)

def yaw(a):
    return axis_angle([0, 1, 0], a)

def between(u, v):
    """shortest-arc rotation taking unit u to v (batched)"""
    u, v = np.broadcast_arrays(norm(u), norm(v))
    c = np.cross(u, v); s = np.linalg.norm(c, axis=-1); d = (u * v).sum(-1)
    c = np.where((s < 1e-9)[..., None], np.array([0, 1.0, 0]), c)
    return axis_angle(c, np.arctan2(s, d))

def frame(p, s):
    """orthonormal basis (columns) with primary p and secondary s"""
    p = norm(np.asarray(p, float)); s = norm(s - p * (s * p).sum(-1, keepdims=True))
    return np.stack([p, s, np.cross(p, s)], -1)

class Rig:
    def __init__(self):
        d = json.load(open(os.path.join(ROOT, 'assets', 'skeleton.json')))['bones']
        order, done = [], set()
        while len(order) < len(d):
            for b in d:
                if b['name'] not in done and (b['parent'] is None or b['parent'] in done):
                    order.append(b); done.add(b['name'])
        self.names = [b['name'] for b in order]; self.i = {n: k for k, n in enumerate(self.names)}
        self.parent = [self.i[b['parent']] if b['parent'] else -1 for b in order]
        self.M = np.array([np.array(b['matrix']).reshape(4, 4).T for b in order])
        self.head = self.M[:, :3, 3].copy(); self.Rrest = self.M[:, :3, :3].copy()
        self.tail = np.array([b['tail'] for b in order])

    def h(self, n):
        return self.head[self.i[n]]

    def fk(self, D, pelvis):
        """D: (F,nb,3,3) world rotation deltas from rest; pelvis: (F,3). returns joint positions (F,nb,3)"""
        F = len(D); P = np.zeros((F, len(self.names), 3))
        for j, p in enumerate(self.parent):
            if p < 0: P[:, j] = self.head[j]
            elif self.names[j] == 'pelvis': P[:, j] = pelvis
            else: P[:, j] = P[:, p] + D[:, p] @ (self.head[j] - self.head[p])
        return P

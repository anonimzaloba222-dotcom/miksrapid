"""Signed distance grids for the body collider (float32, trilinear sampling)."""
import numpy as np, numba as nb, os
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter
from skeleton import load_body, WORK

LO = np.array([-.52, -.30, -.02]); H = .006; DIM = np.array([174, 90, 320])   # 1.04 x 0.54 x 1.92 m

def tri(f):
    f = np.asarray(f); return np.vstack([f[:, :3], f[f[:, 3] >= 0][:, [0, 2, 3]]]) if f.shape[1] == 4 else f
def vnormals(v, f):
    t = tri(f); n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]); o = np.zeros_like(v)
    for k in range(3): np.add.at(o, t[:, k], n)
    return o / (np.linalg.norm(o, axis=1, keepdims=True) + 1e-12)

def grid_points(lo=LO, h=H, dim=DIM):
    g = np.stack(np.meshgrid(*[lo[k] + h * np.arange(dim[k]) for k in range(3)], indexing='ij'), -1); return g

def mesh_sdf(v, f, lo=LO, h=H, dim=DIM, band=.10):
    """distance from dense surface samples, sign from ray parity along X (robust for a closed body)"""
    from embreex import rtcore_scene as rs
    from embreex.mesh_construction import TriangleMesh
    n = vnormals(v, f); g = grid_points(lo, h, dim); P = g.reshape(-1, 3)
    d, i = cKDTree(v).query(P, workers=-1, distance_upper_bound=band); ok = np.isfinite(d); D = np.full(len(P), band)
    q = i[ok]; r = P[ok] - v[q]; pl = np.abs((r * n[q]).sum(1)); D[ok] = np.where(d[ok] < .02, np.maximum(pl, d[ok] * .35), d[ok])
    inside = np.zeros(tuple(dim), np.int16); t = v[tri(f)].astype(np.float32)
    sc = rs.EmbreeScene(); TriangleMesh(sc, t)
    yy, zz = np.meshgrid(lo[1] + h * np.arange(dim[1]) + 1.3e-5, lo[2] + h * np.arange(dim[2]) + 1.7e-5, indexing='ij')
    o = np.stack([np.full(yy.size, lo[0] - .1), yy.ravel(), zz.ravel()], 1).astype(np.float32); dr = np.tile(np.array([[1, 0, 0]], np.float32), (len(o), 1))
    act = np.arange(len(o)); xs = lo[0] + h * np.arange(dim[0])
    for _ in range(24):
        R = sc.run(o[act], dr[act], output=1); hit = R['primID'] >= 0; act = act[hit]
        if not len(act): break
        x = o[act, 0] + R['tfar'][hit]; k = np.searchsorted(xs, x); jj, kk = act // dim[2], act % dim[2]
        m = k < dim[0]; np.add.at(inside, (k[m], jj[m], kk[m]), 1); o[act, 0] = x + 2e-5
    par = np.cumsum(inside, 0) % 2 == 1
    return np.where(par, -D.reshape(tuple(dim)), D.reshape(tuple(dim))).astype(np.float32)

@nb.njit(parallel=True, fastmath=True, cache=True)
def sample(S, lo, h, P):
    n = len(P); d = np.empty(n, np.float64); G = np.empty((n, 3), np.float64); nx, ny, nz = S.shape
    for i in nb.prange(n):
        x = (P[i, 0] - lo[0]) / h; y = (P[i, 1] - lo[1]) / h; z = (P[i, 2] - lo[2]) / h
        x = min(max(x, 0.), nx - 1.001); y = min(max(y, 0.), ny - 1.001); z = min(max(z, 0.), nz - 1.001)
        a, b, c = int(x), int(y), int(z); fx, fy, fz = x - a, y - b, z - c
        c000, c100, c010, c110 = S[a, b, c], S[a+1, b, c], S[a, b+1, c], S[a+1, b+1, c]
        c001, c101, c011, c111 = S[a, b, c+1], S[a+1, b, c+1], S[a, b+1, c+1], S[a+1, b+1, c+1]
        x00, x10, x01, x11 = c000*(1-fx)+c100*fx, c010*(1-fx)+c110*fx, c001*(1-fx)+c101*fx, c011*(1-fx)+c111*fx
        y0, y1 = x00*(1-fy)+x10*fy, x01*(1-fy)+x11*fy; d[i] = y0*(1-fz)+y1*fz
        G[i, 2] = (y1 - y0) / h; G[i, 1] = ((x10 - x00)*(1-fz) + (x11 - x01)*fz) / h
        G[i, 0] = (((c100-c000)*(1-fy)+(c110-c010)*fy)*(1-fz) + ((c101-c001)*(1-fy)+(c111-c011)*fy)*fz) / h
    return d, G

if __name__ == '__main__':
    import time; t = time.time(); v, f, _, _ = load_body(2); S = mesh_sdf(v, f)
    np.save(f'{WORK}/sdf_body.npy', S); print('sdf', S.shape, 'inside vol (L)', round((S < 0).sum() * H**3 * 1000, 1), round(time.time() - t, 1), 's')
    np.save(f'{WORK}/sdf_smooth.npy', gaussian_filter(S, 3.2).astype(np.float32)); print(round(time.time() - t, 1), 's')

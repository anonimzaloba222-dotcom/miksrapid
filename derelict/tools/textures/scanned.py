#!/usr/bin/env python
"""Replace some procedural materials with CC0 photo scans from polyhaven.com. Run after generate.py.

    python tools/textures/scanned.py [download_cache_dir]
"""
import io, json, os, sys, tempfile, urllib.request

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEX = os.path.join(ROOT, "assets_src", "textures")
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "derelict-polyhaven")
S = 1024
USED = {}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "derelict-build"})
    return urllib.request.urlopen(req, timeout=120).read()


def scan(name, turn=False):
    """-> [albedo, normal(OpenGL), arm] float arrays 0..1, and the scan's width in metres."""
    os.makedirs(CACHE, exist_ok=True)
    meta = os.path.join(CACHE, name + ".json")
    if not os.path.exists(meta):
        d = {"files": json.loads(get(f"https://api.polyhaven.com/files/{name}")),
             "info": json.loads(get(f"https://api.polyhaven.com/info/{name}"))}
        open(meta, "w").write(json.dumps(d))
    d = json.load(open(meta))
    files = {k.lower(): v for k, v in d["files"].items()}
    out = []
    for keys in (("diffuse", "diff", "col_01", "col1"), ("nor_gl",), ("arm",)):
        key = next(k for k in keys if k in files)
        path = os.path.join(CACHE, f"{name}_{key}.jpg")
        if not os.path.exists(path):
            open(path, "wb").write(get(files[key]["1k"]["jpg"]["url"]))
        im = Image.open(path).convert("RGB").resize((S, S), Image.LANCZOS)
        out.append(np.asarray(im, np.float32) / 255)
    if turn:  # quarter turn anticlockwise, rotating the normals with it
        out = [np.rot90(a).copy() for a in out]
        n = out[1].copy()
        out[1][..., 0], out[1][..., 1] = 1 - n[..., 1], n[..., 0]
    USED[name] = d["info"].get("name", name)
    return out, d["info"]["dimensions"][0] / 1000


def noise(sigma, seed):
    """Tileable noise, zero mean, unit variance."""
    a = gaussian_filter(np.random.default_rng(seed).standard_normal((S, S)), sigma, mode="wrap")
    return ((a - a.mean()) / a.std()).astype(np.float32)


def grime(maps, seed, amount):
    g = np.clip(noise(70, seed) * 0.6 + noise(14, seed + 1) * 0.3 + noise(3, seed + 2) * 0.15 - 0.1, 0, 1)
    maps[0] *= 1 - amount * g[..., None] * np.array([0.8, 0.92, 1.0], np.float32)
    return maps


def peel(top, under, seed, bias, tint):
    """Plaster or paint flaking off a brick wall: top layer minus ragged holes, with a lit/shadowed lip."""
    field = noise(55, seed) + 0.55 * noise(12, seed + 1) + 0.18 * noise(2.5, seed + 2)
    m = np.clip((field - bias) * 9, 0, 1)[..., None]  # 1 = fallen away
    lum = top[0].mean(-1, keepdims=True)
    coat = np.clip(lum / lum.mean() * np.array(tint, np.float32) / 255, 0, 1)
    edge = gaussian_filter(m[..., 0], 2.5, mode="wrap")
    lip = np.clip(edge - m[..., 0], 0, 1)          # plaster side of the break
    shade = np.clip(m[..., 0] - edge, 0, 1)        # brick side: in the plaster's shadow
    albedo = coat * (1 - m) + under[0] * m
    albedo *= (1 + 0.45 * lip - 0.8 * shade)[..., None]
    height = gaussian_filter(1 - m[..., 0], 1.6, mode="wrap")
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 2.2
    gy = (np.roll(height, 1, 0) - np.roll(height, -1, 0)) * 2.2
    n = (top[1] * (1 - m) + under[1] * m) * 2 - 1
    n[..., 0] -= gx
    n[..., 1] -= gy
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    arm = top[2] * (1 - m) + under[2] * m
    arm[..., 0] *= 1 - 0.7 * shade
    return [np.clip(albedo, 0, 1), n * 0.5 + 0.5, arm]


def save(name, maps, metres):
    for kind, a in zip(("albedo", "normal", "orm"), maps):
        Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save(os.path.join(TEX, f"{name}_{kind}.png"))
    meta["metersPerTile"][name] = round(metres, 2)
    print(name, f"{metres:.2f} m")


meta_path = os.path.join(ROOT, "assets_src", "materials.json")
meta = json.load(open(meta_path))

PLAIN = {  # material: (scan, extra grime, quarter turn)
    "brick_red": ("castle_brick_02_red", 0.25, False),
    "concrete_floor": ("dirty_concrete", 0.45, False),
    "concrete_wall": ("concrete_wall_007", 0.45, False),
    "concrete_ceiling": ("concrete_layers_02", 0.4, False),
    "plaster_dirty": ("concrete_wall_003", 0.35, False),
    "wood_floor": ("weathered_brown_planks", 0.3, False),
    "wood_planks": ("worn_planks", 0.2, True),
    "rust_metal": ("rust_coarse_01", 0.3, False),
    "rubble": ("rubble", 0.45, False),
    "dirt": ("brown_mud_dry", 0.2, False),
    "ground_exterior": ("gravel_embedded_concrete", 0.4, False),
}
for i, (name, (asset, dirt, turn)) in enumerate(PLAIN.items()):
    maps, metres = scan(asset, turn)
    save(name, grime(maps, 100 + i * 3, dirt), metres)

brick, metres = scan("castle_brick_02_red")
plaster, _ = scan("cracked_concrete_wall")
save("plaster_peeling", grime(peel(plaster, brick, 7, 0.75, (118, 150, 138)), 11, 0.4), metres)
save("brick_painted", grime(peel(plaster, brick, 23, 0.35, (184, 176, 158)), 29, 0.4), metres)

json.dump(meta, open(meta_path, "w"), indent=1)
json.dump(USED, open(os.path.join(ROOT, "assets_src", "scanned.json"), "w"), indent=1)

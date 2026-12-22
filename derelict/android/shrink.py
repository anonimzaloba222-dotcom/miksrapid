"""Shrink a copy of assets/ to the sizes the phone preset uses anyway (512 textures, 2048 lightmap and decals)."""
import glob, gzip, json, os, sys
import numpy as np
from PIL import Image

d = sys.argv[1]
man = json.load(open(os.path.join(d, "manifest.json")))
for f in glob.glob(os.path.join(d, "tex", "*.webp")):
    im = Image.open(f)
    if im.width > 512:
        im.resize((512, 512), Image.LANCZOS).save(f, quality=90, method=4)
f = os.path.join(d, man["decals"])
im = Image.open(f)
if im.width > 2048:
    im.resize((2048, 2048), Image.LANCZOS).save(f, quality=90, method=4)
lm = man["lightmap"]
if lm["width"] > 2048:
    p = os.path.join(d, lm["file"])
    a = np.frombuffer(gzip.open(p).read(), np.uint32).reshape(lm["height"], lm["width"])
    scale = np.exp2((a >> 27).astype(np.float32) - 24)
    rgb = np.stack([(a >> s) & 511 for s in (0, 9, 18)], -1) * scale[..., None]
    h, w = a.shape[0] // 2, a.shape[1] // 2
    rgb = rgb.reshape(h, 2, w, 2, 3).mean((1, 3))
    e = np.clip(np.floor(np.log2(np.maximum(rgb.max(-1), 1e-20))) + 16, 0, 31)
    e += np.floor(rgb.max(-1) / np.exp2(e - 24) + 0.5) >= 512
    c = np.clip(np.floor(rgb / np.exp2(e - 24)[..., None] + 0.5), 0, 511).astype(np.uint32)
    out = c[..., 0] | (c[..., 1] << 9) | (c[..., 2] << 18) | (e.astype(np.uint32) << 27)
    with gzip.open(p, "wb", compresslevel=9) as fh:
        fh.write(out.tobytes())
    lm["width"], lm["height"] = w, h
    json.dump(man, open(os.path.join(d, "manifest.json"), "w"), indent=1)

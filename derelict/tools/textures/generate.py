#!/usr/bin/env python
"""Generate every texture and the decal atlas into derelict/assets_src/.

    python tools/textures/generate.py                 # everything
    python tools/textures/generate.py brick_red dirt  # only some materials
    python tools/textures/generate.py --decals        # only the atlas
    python tools/textures/generate.py --sheets DIR    # also write QA contact sheets to DIR
"""
import os
import sys
import json
import time

os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw

import noise
import materials

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'assets_src'))
TEX = os.path.join(ROOT, 'textures')


def build(name):
    t = time.time()
    m = materials.FUNCS[name]()
    mpt = materials.METERS[name]
    alb = np.clip(m['albedo'], 0, 1)
    h = noise.blur(m['height'], 0.6)
    ao = m['ao'] if 'ao' in m else noise.ao_map(h)
    nrm = noise.normal_map(h, mpt)
    if 'alpha' in m:
        al = m['alpha']
        # bleed leaf colour outwards so mips do not fringe
        w = noise.blur(al, 6)
        bleed = noise.blur(alb * al[..., None], 6) / (w[..., None] + 1e-4)
        alb = noise.mix(np.where(w[..., None] > 1e-3, bleed, noise.rgb(62, 84, 30)), alb, al)
        noise.save_rgb(f'{TEX}/{name}_albedo.png', np.dstack([alb, al]))
    else:
        noise.save_rgb(f'{TEX}/{name}_albedo.png', alb)
    noise.save_rgb(f'{TEX}/{name}_normal.png', nrm)
    noise.save_rgb(f'{TEX}/{name}_orm.png', np.dstack([ao, m['rough'], m['metal']]))
    return f'{name} {time.time() - t:.1f}s'


def lit(name):
    """quick shaded preview: raking warm sun from upper left + ambient."""
    a = np.asarray(Image.open(f'{TEX}/{name}_albedo.png').convert('RGB'), np.float32) / 255
    n = np.asarray(Image.open(f'{TEX}/{name}_normal.png'), np.float32) / 127.5 - 1
    o = np.asarray(Image.open(f'{TEX}/{name}_orm.png'), np.float32) / 255
    L = np.array([-0.6, 0.55, 0.58])
    L /= np.linalg.norm(L)
    ndl = np.clip(n @ L, 0, 1)
    lin = a ** 2.2
    c = lin * (ndl[..., None] * np.array([2.0, 1.6, 1.15]) + o[..., :1] * np.array([0.35, 0.4, 0.5]))
    return np.clip(c, 0, 1) ** (1 / 2.2)


def sheets(out_dir, names):
    os.makedirs(out_dir, exist_ok=True)
    for page in range(0, len(names), 6):
        sub = names[page:page + 6]
        S = 512
        im = Image.new('RGB', (S * 3, S * 2 + 0), 'black')
        for i, n in enumerate(sub):
            c = Image.fromarray((lit(n) * 255).astype(np.uint8))
            tiled = Image.new('RGB', (2048, 2048))
            for k in range(4):
                tiled.paste(c, ((k % 2) * 1024, (k // 2) * 1024))
            tiled = tiled.resize((S, S), Image.LANCZOS)
            ImageDraw.Draw(tiled).text((6, 4), n + ' 2x2', fill=(255, 255, 0))
            im.paste(tiled, ((i % 3) * S, (i // 3) * S))
        im.save(f'{out_dir}/sheet{page // 6}.jpg', quality=90)
    # close-up crops at 1:1
    for page in range(0, len(names), 6):
        sub = names[page:page + 6]
        im = Image.new('RGB', (1536, 1024))
        for i, n in enumerate(sub):
            c = Image.fromarray((lit(n)[:512, :512] * 255).astype(np.uint8))
            ImageDraw.Draw(c).text((6, 4), n, fill=(255, 255, 0))
            im.paste(c, ((i % 3) * 512, (i // 3) * 512))
        im.save(f'{out_dir}/crop{page // 6}.jpg', quality=90)


def main():
    args = sys.argv[1:]
    sheet_dir = None
    if '--sheets' in args:
        i = args.index('--sheets')
        sheet_dir = args[i + 1]
        del args[i:i + 2]
    only_decals = '--decals' in args
    args = [a for a in args if a != '--decals']
    os.makedirs(TEX, exist_ok=True)
    names = [] if only_decals else (args or materials.ORDER)
    if names:
        with Pool(min(3, len(names))) as p:
            for msg in p.imap_unordered(build, names):
                print(msg, flush=True)
    with open(f'{ROOT}/materials.json', 'w') as f:
        json.dump({'order': materials.ORDER, 'metersPerTile': materials.METERS}, f, indent=1)
    if only_decals or not args:
        import decals
        t = time.time()
        decals.build(ROOT, sheet_dir)
        print(f'decals {time.time() - t:.1f}s')
    if sheet_dir and names:
        sheets(sheet_dir, names)


if __name__ == '__main__':
    main()

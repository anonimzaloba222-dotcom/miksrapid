#!/usr/bin/env python3
"""Copies the survivor's runtime assets from ../survivor/assets into assets/char/, shrinking embedded textures to 2048.
Repeatable: run again whenever the character or the animations change. Needs pillow."""
import io, json, shutil, struct, sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / 'survivor' / 'assets'
DST = ROOT / 'assets' / 'char'
MAX = 2048

def shrink(src, dst):
    data = src.read_bytes()
    n = struct.unpack_from('<I', data, 12)[0]
    j = json.loads(data[20:20 + n])
    blob = data[28 + n:]
    views = j.get('bufferViews', [])
    chunks = [blob[v.get('byteOffset', 0):v.get('byteOffset', 0) + v['byteLength']] for v in views]
    for im in j.get('images', []):
        i = im['bufferView']
        pic = Image.open(io.BytesIO(chunks[i]))
        if max(pic.size) <= MAX:
            continue
        pic.thumbnail((MAX, MAX), Image.LANCZOS)
        out = io.BytesIO()
        if pic.mode in ('RGBA', 'LA', 'P'):
            pic.convert('RGBA').save(out, 'WEBP', quality=90)
            im['mimeType'] = 'image/webp'
        else:
            pic.convert('RGB').save(out, 'JPEG', quality=90)
            im['mimeType'] = 'image/jpeg'
        chunks[i] = out.getvalue()
    body = bytearray()
    for v, c in zip(views, chunks):
        body += b'\0' * (-len(body) % 4)
        v['byteOffset'], v['byteLength'] = len(body), len(c)
        body += c
    body += b'\0' * (-len(body) % 4)
    j['buffers'] = [{'byteLength': len(body)}]
    head = json.dumps(j, separators=(',', ':')).encode()
    head += b' ' * (-len(head) % 4)
    dst.write_bytes(struct.pack('<4sII', b'glTF', 2, 28 + len(head) + len(body)) +
                    struct.pack('<I4s', len(head), b'JSON') + head + struct.pack('<I4s', len(body), b'BIN\0') + bytes(body))

DST.mkdir(parents=True, exist_ok=True)
for name in ('character.glb', 'anims.glb'):
    if (SRC / name).exists():
        shrink(SRC / name, DST / name)
        print(name, (DST / name).stat().st_size)
    else:
        print('missing', name)
for name in ('anims.json', 'CREDITS.md'):
    if (SRC / name).exists():
        shutil.copyfile(SRC / name, DST / name)

// Writes a small dummy asset set matching CONTRACT.md, so the runtime can be tested without the bake.
// node tools/make_dummy_assets.mjs <output dir>
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

const out = process.argv[2];
if (!out) { console.error('usage: node tools/make_dummy_assets.mjs <output dir>'); process.exit(1); }
fs.mkdirSync(path.join(out, 'tex'), { recursive: true });

const crcT = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = b => { let c = 0xffffffff; for (const x of b) c = crcT[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function png(w, h, rgba) {
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type), data]);
    const c = Buffer.alloc(4); c.writeUInt32BE(crc(body));
    return Buffer.concat([len, body, c]);
  };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 6;
  const raw = Buffer.alloc((w * 4 + 1) * h);
  for (let y = 0; y < h; y++) Buffer.from(rgba.buffer, rgba.byteOffset + y * w * 4, w * 4).copy(raw, y * (w * 4 + 1) + 1);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}
const rgb9e5 = (r, g, b) => {
  const max = Math.max(r, g, b, 1e-9);
  let e = Math.max(-15, Math.min(15, Math.floor(Math.log2(max)))) + 1;
  let s = Math.pow(2, e - 9);
  if (Math.round(max / s) > 511) { e++; s *= 2; }
  const q = v => Math.max(0, Math.min(511, Math.round(v / s)));
  return (q(r) | (q(g) << 9) | (q(b) << 18) | ((e + 15) << 27)) >>> 0;
};
const gz = (name, arr) => fs.writeFileSync(path.join(out, name), zlib.gzipSync(Buffer.from(arr.buffer, arr.byteOffset, arr.byteLength)));

const hash = (x, y, s) => { const v = Math.sin(x * 127.1 + y * 311.7 + s * 74.7) * 43758.5453; return v - Math.floor(v); };
const noise = (x, y, per, s) => {
  const xi = Math.floor(x), yi = Math.floor(y), fx = x - xi, fy = y - yi;
  const h = (i, j) => hash(((xi + i) % per + per) % per, ((yi + j) % per + per) % per, s);
  const u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy);
  return (h(0, 0) * (1 - u) + h(1, 0) * u) * (1 - v) + (h(0, 1) * (1 - u) + h(1, 1) * u) * v;
};

// ---- materials
const NAMES = ['brick_red', 'brick_painted', 'plaster_peeling', 'plaster_dirty', 'concrete_floor', 'concrete_wall', 'concrete_ceiling', 'wood_floor',
  'wood_planks', 'rust_metal', 'painted_metal', 'fabric_mattress', 'fabric_nylon', 'fabric_sofa', 'cardboard', 'paper_litter', 'rubble', 'dirt',
  'tile_dirty', 'plastic', 'charred', 'leaf', 'ground_exterior', 'facade_exterior'];
const BASE = [[140, 66, 48], [170, 160, 140], [178, 168, 145], [160, 148, 128], [120, 114, 104], [130, 126, 118], [128, 124, 118], [110, 76, 48],
  [130, 98, 64], [112, 66, 38], [150, 150, 150], [150, 140, 122], [150, 150, 150], [140, 140, 140], [146, 112, 72], [180, 172, 155], [120, 100, 84],
  [86, 70, 50], [150, 156, 150], [170, 170, 170], [30, 28, 26], [86, 108, 40], [110, 98, 76], [150, 108, 84]];
const S = 256, N = NAMES.length;
const files = { albedo: [], normal: [], orm: [] };
for (let l = 0; l < N; l++) {
  const alb = new Uint8Array(S * S * 4), nrm = new Uint8Array(S * S * 4), orm = new Uint8Array(S * S * 4);
  const height = new Float32Array(S * S), shade = new Float32Array(S * S);
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    let h = noise(x / 32, y / 32, 8, l) * 0.5 + noise(x / 8, y / 8, 32, l + 1) * 0.3 + noise(x / 2, y / 2, 128, l + 2) * 0.2;
    let m = 0.6 + 0.8 * h;
    if (NAMES[l].startsWith('brick')) {
      const row = Math.floor(y / 32), bx = (x + (row % 2) * 40) % 256;
      if (y % 32 < 4 || bx % 80 < 4) { m = 1.25; h = 0.1; } else m *= 0.75 + 0.5 * hash(Math.floor(bx / 80), row, l);
    }
    if (NAMES[l].startsWith('wood') && (y % 42 < 2)) { m *= 0.4; h = 0; }
    height[y * S + x] = h; shade[y * S + x] = m;
  }
  const H = (a, b) => height[((b + S) % S) * S + (a + S) % S];
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    const i = (y * S + x) * 4, m = shade[y * S + x];
    const dx = (H(x + 1, y) - H(x - 1, y)) * 3, dy = (H(x, y - 1) - H(x, y + 1)) * 3;
    const len = Math.hypot(dx, dy, 1);
    let a = 255;
    if (NAMES[l] === 'leaf') { const cx = (x % 64) - 32, cy = (y % 64) - 32; a = cx * cx / 700 + cy * cy / 250 < 1 ? 255 : 0; }
    alb.set([Math.min(255, BASE[l][0] * m), Math.min(255, BASE[l][1] * m), Math.min(255, BASE[l][2] * m), a], i);
    nrm.set([127.5 - dx / len * 127.5, 127.5 - dy / len * 127.5, 127.5 + 127.5 / len, 255], i);
    orm.set([200 + 55 * height[y * S + x], NAMES[l].includes('metal') ? 130 : 200, l === 9 ? 180 : 0, 255], i);
  }
  for (const [k, d] of [['albedo', alb], ['normal', nrm], ['orm', orm]]) {
    const f = `tex/${l}_${k}.png`;
    fs.writeFileSync(path.join(out, f), png(S, S, d));
    files[k].push(f);
  }
}

// ---- decal atlas: a few sprayed scribbles
const D = 1024, dec = new Uint8Array(D * D * 4);
const cols = [[220, 40, 120], [40, 190, 210], [235, 225, 215], [20, 20, 22]];
for (let k = 0; k < 4; k++) {
  const ox = (k % 2) * 512, oy = (k >> 1) * 512;
  for (let s = 0; s < 2600; s++) {
    const px = 40 + (s / 2600) * 430 + Math.sin(s * 0.031 + k) * 40, py = 256 + Math.sin(s * 0.017 * (k + 1)) * 130 + Math.cos(s * 0.043) * 40;
    for (let j = -11; j <= 11; j++) for (let i = -11; i <= 11; i++) {
      const d = Math.hypot(i, j); if (d > 11) continue;
      const q = ((oy + Math.round(py) + j) * D + ox + Math.round(px) + i) * 4;
      const a = Math.round(255 * Math.min(1, (11 - d) / 5));
      if (a > dec[q + 3]) dec.set([...cols[k], a], q);
    }
  }
}
fs.writeFileSync(path.join(out, 'decals.png'), png(D, D, dec));

// ---- geometry. Runtime space: y up, -z north.
const LW = 1024, LH = 1024, CELLS = 16, CW = LW / CELLS;
const lm = new Uint32Array(LW * LH);
let cell = 0;
const meshes = { opaque: [], cutout: [], decal: [], glass: [] };
const colliders = [];
const srgb = c => Math.pow(c / 255, 2.2);
// openings act as area lights for the fake bake
const lights = [[-5, 1.6, -1.5, 1.0], [-5, 1.6, 2, 0.8], [1, 3.2, 0, 1.2]];
const bakeAt = (p, n, exterior) => {
  if (exterior) return [1.4, 1.25, 1.2];
  let e = 0;
  for (const [x, y, z, s] of lights) {
    const d = [x - p[0], y - p[1], z - p[2]], l = Math.hypot(...d) + 1e-4;
    e += s * (0.3 + Math.max(0, (d[0] * n[0] + d[1] * n[1] + d[2] * n[2]) / l)) / (1 + l * l * 0.22);
  }
  return [0.09 + 0.75 * e, 0.07 + 0.62 * e, 0.06 + 0.5 * e];
};
// quad: origin o, edges a and b; normal = a x b
function quad(mesh, o, a, b, layer, { tint = [255, 255, 255], uvScale = 0.5, exterior = false, uvRect = null } = {}) {
  let n = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const nl = Math.hypot(...n); n = n.map(v => v / nl);
  const at = (u, v) => [0, 1, 2].map(i => o[i] + a[i] * u + b[i] * v);
  const cx = cell % CELLS, cy = Math.floor(cell / CELLS) % CELLS; cell++;
  for (let y = 0; y < CW; y++) for (let x = 0; x < CW; x++) {
    const u = Math.min(1, Math.max(0, (x - 1.5) / (CW - 4))), v = Math.min(1, Math.max(0, (y - 1.5) / (CW - 4)));
    lm[(cy * CW + y) * LW + cx * CW + x] = rgb9e5(...bakeAt(at(u, v), n, exterior));
  }
  const la = Math.hypot(...a), lb = Math.hypot(...b);
  for (const [u, v] of [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]]) {
    const uv0 = uvRect ? [uvRect[0] + (uvRect[2] - uvRect[0]) * u, uvRect[1] + (uvRect[3] - uvRect[1]) * v] : [u * la * uvScale, v * lb * uvScale];
    meshes[mesh].push(...at(u, v), ...n, ...uv0, (cx * CW + 2 + u * (CW - 4)) / LW, (cy * CW + 2 + v * (CW - 4)) / LH, layer, ...tint.map(srgb));
  }
}
function box(min, max, layer, opts = {}, collide = true) {
  const [x0, y0, z0] = min, [x1, y1, z1] = max, dx = x1 - x0, dy = y1 - y0, dz = z1 - z0;
  quad('opaque', [x0, y1, z1], [dx, 0, 0], [0, 0, -dz], layer, opts);
  quad('opaque', [x0, y0, z0], [dx, 0, 0], [0, 0, dz], layer, opts);
  quad('opaque', [x0, y0, z1], [dx, 0, 0], [0, dy, 0], layer, opts);
  quad('opaque', [x1, y0, z0], [-dx, 0, 0], [0, dy, 0], layer, opts);
  quad('opaque', [x1, y0, z1], [0, 0, -dz], [0, dy, 0], layer, opts);
  quad('opaque', [x0, y0, z0], [0, 0, dz], [0, dy, 0], layer, opts);
  if (collide) colliders.push([...min, ...max]);
}
box([-5, -0.3, -4], [5, 0, 4], 4);                       // floor
box([-5.3, 0, -4.3], [5.3, 3.2, -4], 0);                 // north brick
box([-5.3, 0, 4], [5.3, 3.2, 4.3], 2);                   // south plaster
box([5, 0, -4], [5.3, 3.2, 4], 3);                       // east
for (const [z0, z1] of [[-4, -2.4], [-0.6, 1.1], [2.9, 4]]) box([-5.3, 0, z0], [-5, 3.2, z1], 2); // west piers
for (const [z0, z1] of [[-2.4, -0.6], [1.1, 2.9]]) {     // two windows
  box([-5.3, 0, z0], [-5, 0.9, z1], 0);
  box([-5.3, 2.5, z0], [-5, 3.2, z1], 0);
  colliders.push([-5.3, 0.9, z0, -5, 2.5, z1]);
  const zm = (z0 + z1) / 2;
  box([-5.18, 0.9, zm - 0.03], [-5.12, 2.5, zm + 0.03], 8, {}, false);
  box([-5.18, 1.7, z0], [-5.12, 1.76, z1], 8, {}, false);
  quad('glass', [-5.15, 0.9, zm], [0, 0, z0 - zm], [0, 0.8, 0], 0); // one pane survives
}
for (const [x0, x1, z0, z1] of [[-5.3, 0, -4.3, 4.3], [2.2, 5.3, -4.3, 4.3], [0, 2.2, -4.3, -1], [0, 2.2, 1, 4.3]]) box([x0, 3.2, z0], [x1, 3.45, z1], 6); // roof with a hole
box([1.5, 0, -3.6], [2.6, 0.75, -2.8], 8);
box([1.8, 0.75, -3.4], [2.3, 1.15, -3.0], 14);
box([-1.5, 0, 2.6], [0.6, 0.22, 3.7], 11);
for (let i = 0; i < 5; i++) box([3.6, 0, 1 - i * 0.28 - 0.28], [5, (i + 1) * 0.17, 1 - i * 0.28], 4); // steps
box([3.6, 0, -2.4], [5, 0.85, -0.4], 5);
box([-2.2, 0.0, -1.2], [-1.6, 0.9, -0.6], 9);
quad('opaque', [-30, -0.32, 30], [60, 0, 0], [0, 0, -60], 22, { exterior: true }); // ground outside
for (let i = 0; i < 90; i++) { // rubble, debris, paper
  const x = -4.5 + hash(i, 1, 1) * 9, z = -3.7 + hash(i, 2, 1) * 7.4, s = 0.03 + hash(i, 3, 1) * 0.09;
  box([x, 0, z], [x + s * 1.6, s * 0.7, z + s], i % 3 ? 16 : 15, {}, false);
  if (cell >= CELLS * CELLS - 80) break;
}
for (let i = 0; i < 40; i++) quad('cutout', [-4.97, 0.9 + hash(i, 5, 2) * 1.5, -2.45 + hash(i, 6, 2) * 0.6], [0, 0, -0.22], [0.05 * hash(i, 7, 2), 0.22, 0], 21, { uvRect: [0, 0, 0.25, 0.25] });
// decals (atlas quadrants, v up)
const R = k => [(k % 2) * 0.5, 0.5 - (k >> 1) * 0.5, (k % 2) * 0.5 + 0.5, 1 - (k >> 1) * 0.5];
const decal = (o, a, b, k) => quad('decal', o, a, b, 0.5, { uvRect: R(k) });
decal([-2.8, 0.5, -3.999], [2.6, 0, 0], [0, 1.6, 0], 0);
decal([0.4, 0.9, -3.998], [2.2, 0, 0], [0, 1.4, 0], 1);
decal([4.999, 0.9, -0.2], [0, 0, 2.4], [0, 1.6, 0], 2);
decal([2.5, 0.4, 3.999], [-3, 0, 0], [0, 1.8, 0], 3);

const meta = {};
for (const [k, v] of Object.entries(meshes)) {
  meta[k] = { file: `${k}.bin.gz`, count: v.length / 14 };
  if (v.length) gz(`${k}.bin.gz`, new Float32Array(v));
}
gz('lightmap.bin.gz', lm);

// ---- probe: analytic room seen from its centre
const probe = new Uint32Array(512 * 256);
for (let y = 0; y < 256; y++) for (let x = 0; x < 512; x++) {
  const th = (y + 0.5) / 256 * Math.PI, ph = ((x + 0.5) / 512 - 0.5) * 2 * Math.PI;
  const d = [Math.sin(th) * Math.cos(ph), Math.cos(th), Math.sin(th) * Math.sin(ph)];
  const t = Math.min(Math.abs(5 / d[0]), Math.abs(1.6 / d[1]), Math.abs(4 / d[2]));
  const p = [d[0] * t, 1.6 + d[1] * t, d[2] * t];
  const window = p[0] < -4.99 && p[1] > 0.9 && p[1] < 2.5 && ((p[2] > -2.4 && p[2] < -0.6) || (p[2] > 1.1 && p[2] < 2.9));
  const hole = p[1] > 3.19 && p[0] > 0 && p[0] < 2.2 && Math.abs(p[2]) < 1;
  const e = bakeAt(p, p[1] < 0.01 ? [0, 1, 0] : [0, 0, 0], false);
  probe[y * 512 + x] = window ? rgb9e5(5, 3.4, 2) : hole ? rgb9e5(1.2, 1.7, 2.8) : rgb9e5(e[0] * 0.3, e[1] * 0.27, e[2] * 0.24);
}
gz('probe0.bin.gz', probe);

fs.writeFileSync(path.join(out, 'manifest.json'), JSON.stringify({
  stride: 14, meshes: meta, layers: N, ...files, decals: 'decals.png',
  lightmap: { file: 'lightmap.bin.gz', width: LW, height: LH },
  sun: { dir: [-0.865, 0.276, 0.419], irradiance: [14, 8.6, 4.4] },
  sky: { zenith: [0.18, 0.3, 0.62], horizon: [1.0, 0.62, 0.36], ground: [0.12, 0.09, 0.07], strength: 2.2 },
  probes: [{ pos: [0, 1.6, 0], boxMin: [-5, 0, -4], boxMax: [5, 3.2, 4], file: 'probe0.bin.gz', width: 512, height: 256 }],
  colliders, spawn: { pos: [2.6, 0, 1.6], yaw: 1.05, pitch: -0.08 },
  shots: [
    { name: 'spawn', pos: [2.6, 1.65, 1.6], yaw: 1.05, pitch: -0.08 },
    { name: 'windows', pos: [0.5, 1.65, 2.8], yaw: 1.05, pitch: -0.12 },
    { name: 'tags', pos: [1.0, 1.55, 0.8], yaw: 0.25, pitch: -0.1 },
  ],
}, null, 1));
console.log('dummy assets written to', out);

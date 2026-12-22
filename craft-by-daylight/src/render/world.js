// Особняк и сад: статическая геометрия слита по материалам, динамика — отдельными объектами.
import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { T } from '../sim/map.js';

const WALL_H = 3.4;
let textureCache = null;
export function loadTextures(maxAniso = 4) {
  if (textureCache) return textureCache;
  const loader = new THREE.TextureLoader();
  const pending = [];
  const load = (name, srgb) => {
    let t;
    pending.push(new Promise((res) => { t = loader.load(`assets/tex/${name}.jpg`, res, undefined, res); }));
    t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = maxAniso;
    if (srgb) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };
  const out = {};
  for (const n of ['floor', 'planks', 'wallpaper', 'brick', 'cobble', 'ground', 'rust', 'plaster', 'wood', 'marble', 'roof', 'velvet']) {
    out[n] = { map: load(`${n}_d`, true), normalMap: load(`${n}_n`), roughnessMap: load(`${n}_r`) };
  }
  out.ready = Promise.all(pending);
  textureCache = out;
  return out;
}

export function makeMaterials(tex, quality) {
  const std = (t, o = {}) => new THREE.MeshStandardMaterial({
    ...(t ? { map: t.map, normalMap: quality > 0 ? t.normalMap : null, roughnessMap: quality > 0 ? t.roughnessMap : null } : {}), ...o,
  });
  return {
    floor: std(tex.floor, { color: 0xb9a595, roughness: 0.75 }),
    marble: std(tex.marble, { color: 0x8d8a92, roughness: 0.25, metalness: 0.15 }),
    ground: std(tex.ground, { color: 0x8a8f80, roughness: 0.95 }),
    cobble: std(tex.cobble, { color: 0x8c93a0, roughness: 0.28, metalness: 0.25, envMapIntensity: 1.6 }),
    wallpaper: std(tex.wallpaper, { color: 0x9c8a86 }),
    wainscot: std(tex.wood, { color: 0x9a7a66, roughness: 0.45 }),
    brick: std(tex.brick, { color: 0x8d7a74 }),
    wood: std(tex.wood, { color: 0xa88670, roughness: 0.4 }),
    planks: std(tex.planks, { color: 0xc0a488 }),
    rust: std(tex.rust, { color: 0xb8a89c, metalness: 0.65, roughness: 0.55 }),
    plaster: std(tex.plaster, { color: 0x6a605c }),
    roof: std(tex.roof, { color: 0x555a66 }),
    velvet: std(tex.velvet, { color: 0x8a2430, roughness: 0.95 }),
    linen: std(null, { color: 0xb9b2a2, roughness: 0.95 }),
    iron: std(null, { color: 0x23252b, metalness: 0.85, roughness: 0.4 }),
    brass: std(null, { color: 0xb08a3c, metalness: 0.9, roughness: 0.3 }),
    black: std(null, { color: 0x0c0b0d, roughness: 0.18, metalness: 0.2 }),
    leaf: std(null, { color: 0x1e3322, roughness: 0.9, flatShading: true }),
    stone: std(tex.plaster, { color: 0x8b8f94, roughness: 0.85 }),
    water: std(null, { color: 0x1c2c3a, roughness: 0.04, metalness: 0.6, transparent: true, opacity: 0.85 }),
    glass: std(null, { color: 0x20344c, roughness: 0.05, metalness: 0.5, transparent: true, opacity: 0.38, emissive: 0x14243c }),
    book: [0x6a1f22, 0x1f3a52, 0x2c4a2c, 0x6a5420, 0x3c2448].map((c) => std(null, { color: c, roughness: 0.7 })),
    flame: new THREE.MeshBasicMaterial({ color: 0xffb060 }),
    bulb: new THREE.MeshBasicMaterial({ color: 0xffd9a0 }),
    ceiling: new THREE.MeshBasicMaterial({ color: 0x100c0d }),
  };
}

export function glowTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'), gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.4, 'rgba(255,255,255,0.35)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}
export function sprite(tex, color, size, opacity = 1) {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending }));
  s.scale.set(size, size, 1);
  return s;
}

// Накопитель статических деталей: по одному мешу на материал.
export class Batch {
  constructor() { this.m = new Map(); }
  add(mat, geo, x, y, z, ry = 0, rx = 0, rz = 0) {
    const g = geo.index ? geo.toNonIndexed() : geo;
    const mx = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rx, ry, rz));
    mx.setPosition(x, y, z);
    g.applyMatrix4(mx);
    if (!this.m.has(mat)) this.m.set(mat, []);
    this.m.get(mat).push(g);
  }
  // бокс с текстурой в мировом масштабе (1 повтор на tile метров)
  box(mat, sx, sy, sz, x, y, z, ry = 0, tile = 2) {
    const g = new THREE.BoxGeometry(sx, sy, sz);
    const uv = g.attributes.uv, dims = [[sz, sy], [sz, sy], [sx, sz], [sx, sz], [sx, sy], [sx, sy]];
    for (let f = 0; f < 6; f++) for (let v = 0; v < 4; v++) {
      const i = f * 4 + v;
      uv.setXY(i, (uv.getX(i) * dims[f][0]) / tile + (x + z) / tile, (uv.getY(i) * dims[f][1]) / tile + y / tile);
    }
    this.add(mat, g, x, y, z, ry);
  }
  cyl(mat, rt, rb, h, x, y, z, seg = 10, rx = 0, rz = 0) { this.add(mat, new THREE.CylinderGeometry(rt, rb, h, seg), x, y, z, 0, rx, rz); }
  build(parent, shadows = true) {
    for (const [mat, list] of this.m) {
      const mesh = new THREE.Mesh(mergeGeometries(list), mat);
      mesh.castShadow = shadows && mat.type !== 'MeshBasicMaterial' && !mat.transparent;
      mesh.receiveShadow = shadows;
      mesh.matrixAutoUpdate = false;
      parent.add(mesh);
    }
  }
}

function floorGeometry(map, type) {
  const pos = [], uv = [], nor = [], idx = [];
  for (let y = 0; y < map.H; y++) for (let x = 0; x < map.W; x++) {
    if (map.floor[y * map.W + x] !== type) continue;
    const n = pos.length / 3;
    for (const [dx, dy] of [[0, 0], [0, 1], [1, 1], [1, 0]]) { pos.push(x + dx, 0, y + dy); uv.push((x + dx) / 3, -(y + dy) / 3); nor.push(0, 1, 0); }
    idx.push(n, n + 1, n + 2, n, n + 2, n + 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setIndex(idx);
  return g;
}

function buildWalls(b, M, map) {
  const at = (x, y) => (x < 0 || y < 0 || x >= map.W || y >= map.H ? 0 : map.solid[y * map.W + x]);
  const isWall = (x, y) => at(x, y) === 1 || at(x, y) === 2;
  const outer = (x, y) => x === 10 || x === 41 || y === 8 || y === 31;
  for (let y = 0; y < map.H; y++) for (let x = 0; x < map.W; x++) {
    const v = at(x, y), cx = x + 0.5, cz = y + 0.5;
    if (v === 3) {
      const h = x === 0 || x === map.W - 1;
      b.box(M.brick, h ? 0.5 : 1, 1.1, h ? 1 : 0.5, cx, 0.55, cz);
      for (let i = 0; i < 3; i++) {
        const o = i / 3 - 0.33, px = cx + (h ? 0 : o), pz = cz + (h ? o : 0);
        b.cyl(M.iron, 0.03, 0.03, 1.5, px, 1.85, pz, 5);
        b.cyl(M.iron, 0, 0.07, 0.18, px, 2.68, pz, 4);
      }
      continue;
    }
    if (v !== 1 && v !== 2) continue;
    const win = v === 2, ext = outer(x, y);
    const pane = (sx, sz, px, pz) => {
      if (win) {
        b.box(ext ? M.brick : M.wallpaper, sx, 0.95, sz, px, 0.475, pz);
        b.box(M.wallpaper, sx, 0.75, sz, px, WALL_H - 0.375, pz);
      } else b.box(ext ? M.brick : M.wallpaper, sx, WALL_H, sz, px, WALL_H / 2, pz);
      b.box(M.wainscot, sx + 0.07, 0.95, sz + 0.07, px, 0.475, pz, 0, 1.2);
      b.box(M.wood, sx + 0.12, 0.09, sz + 0.12, px, 0.99, pz);
      b.box(M.wood, sx + 0.1, 0.16, sz + 0.1, px, WALL_H - 0.08, pz);
    };
    const alongX = isWall(x - 1, y) || isWall(x + 1, y), alongZ = isWall(x, y - 1) || isWall(x, y + 1);
    const T0 = 0.6;
    if (win) {
      const h = alongX;
      pane(h ? 1 : T0, h ? T0 : 1, cx, cz);
      b.box(M.glass, h ? 1 : 0.04, 1.7, h ? 0.04 : 1, cx, 1.8, cz);
      b.box(M.wood, h ? 0.05 : 0.12, 1.7, h ? 0.12 : 0.05, cx, 1.8, cz);
      b.box(M.wood, h ? 1 : 0.12, 0.05, h ? 0.12 : 1, cx, 1.9, cz);
      continue;
    }
    // стена: центральный столбик и плечи к соседям
    if (alongX && !alongZ) pane(1, T0, cx, cz);
    else if (alongZ && !alongX) pane(T0, 1, cx, cz);
    else {
      pane(T0 + 0.02, T0 + 0.02, cx, cz);
      const arm = (1 - T0) / 2;
      if (isWall(x - 1, y)) pane(arm, T0, x + arm / 2, cz);
      if (isWall(x + 1, y)) pane(arm, T0, x + 1 - arm / 2, cz);
      if (isWall(x, y - 1)) pane(T0, arm, cx, y + arm / 2);
      if (isWall(x, y + 1)) pane(T0, arm, cx, y + 1 - arm / 2);
    }
  }
  // притолоки над проёмами
  const lintel = (x, y, w, d) => { b.box(M.wallpaper, w, 0.6, d, x, WALL_H - 0.3, y); b.box(M.wood, w + 0.1, 0.12, d + 0.1, x, WALL_H - 0.62, y); };
  lintel(26, 8.5, 4, 0.6); lintel(26, 31.5, 4, 0.6);
  for (const y of [14, 26]) { lintel(10.5, y, 0.6, 2); lintel(41.5, y, 0.6, 2); }
  for (const y of [12, 28]) { lintel(20.5, y, 0.6, 2); lintel(31.5, y, 0.6, 2); }
  lintel(15, 19.5, 2, 0.6); lintel(37, 19.5, 2, 0.6);
}

function buildFurniture(b, M, map, flames) {
  let seed = 5; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (const f of map.furniture) {
    const cx = f.x + f.w / 2, cz = f.y + f.h / 2, { w, h } = f;
    switch (f.type) {
      case 'shelf': {
        b.box(M.wood, w, 0.12, 0.8, cx, 0.06, cz); b.box(M.wood, w, 2.4, 0.08, cx, 1.2, cz);
        for (let i = 0; i <= w; i++) b.box(M.wood, 0.1, 2.4, 0.8, f.x + i * (w - 0.1) / w + 0.05, 1.2, cz);
        for (const y of [0.75, 1.45, 2.15]) {
          b.box(M.wood, w, 0.07, 0.8, cx, y - 0.3, cz);
          for (const side of [-0.2, 0.2]) for (let x = f.x + 0.18; x < f.x + w - 0.18; x += 0.09 + rnd() * 0.05) {
            const bh = 0.3 + rnd() * 0.2;
            b.box(M.book[(rnd() * 5) | 0], 0.07, bh, 0.28, x, y - 0.27 + bh / 2, cz + side);
          }
        }
        b.box(M.wood, w + 0.1, 0.12, 0.9, cx, 2.45, cz);
        break;
      }
      case 'table': {
        b.box(M.wood, w - 0.5, 0.12, h - 0.6, cx, 0.9, cz);
        for (const sx of [-1, 1]) for (const sz of [-1, 1]) b.cyl(M.wood, 0.09, 0.06, 0.86, cx + sx * (w / 2 - 0.5), 0.43, cz + sz * (h / 2 - 0.55));
        b.box(M.velvet, 0.7, 0.02, h - 0.55, cx, 0.975, cz);
        for (const o of [-1, 1]) {
          b.cyl(M.brass, 0.03, 0.1, 0.4, cx + o, 1.16, cz);
          b.cyl(M.linen, 0.025, 0.025, 0.18, cx + o, 1.45, cz);
          flames.push([cx + o, 1.6, cz, 0.35]);
        }
        for (const o of [-0.9, 0, 0.9]) for (const sz of [-1, 1]) b.cyl(M.linen, 0.16, 0.14, 0.03, cx + o, 0.99, cz + sz * 0.8, 14);
        break;
      }
      case 'desk':
        b.box(M.wood, w, 0.1, 0.8, cx, 0.85, cz); b.box(M.wood, 0.5, 0.82, 0.75, f.x + 0.3, 0.41, cz); b.box(M.wood, 0.1, 0.82, 0.75, f.x + w - 0.1, 0.41, cz);
        b.box(M.linen, 0.4, 0.02, 0.3, cx, 0.91, cz); b.cyl(M.brass, 0.05, 0.09, 0.3, cx + 0.6, 1.05, cz);
        flames.push([cx + 0.6, 1.3, cz, 0.3]);
        break;
      case 'fireplace':
        b.box(M.stone, w, 1.5, 0.75, cx, 0.75, cz); b.box(M.marble, w + 0.3, 0.12, 0.95, cx, 1.55, cz);
        b.box(M.black, w - 0.7, 0.85, 0.78, cx, 0.45, cz); b.box(M.brick, w - 0.4, WALL_H - 1.6, 0.55, cx, 1.6 + (WALL_H - 1.6) / 2, cz);
        for (const o of [-0.25, 0.05, 0.3]) flames.push([cx + o, 0.3, cz + (f.y < 20 ? 0.42 : -0.42), 0.55 - Math.abs(o) * 0.5]);
        break;
      case 'sofa':
        b.box(M.velvet, w, 0.4, 0.95, cx, 0.35, cz); b.box(M.velvet, w, 0.8, 0.25, cx, 0.9, cz + 0.36);
        for (const o of [-1, 1]) b.cyl(M.velvet, 0.18, 0.18, 0.95, cx + o * (w / 2 - 0.15), 0.68, cz, 10, Math.PI / 2);
        for (const o of [-1, 1]) for (const s of [-1, 1]) b.cyl(M.wood, 0.05, 0.03, 0.15, cx + o * (w / 2 - 0.15), 0.08, cz + s * 0.35);
        break;
      case 'piano':
        b.box(M.black, w, 0.35, h, cx, 0.95, cz); b.box(M.black, w, 0.06, h, cx, 1.55, cz - 0.1); b.box(M.linen, w - 0.3, 0.05, 0.22, cx, 1.02, f.y + h + 0.05);
        b.cyl(M.brass, 0.02, 0.02, 0.5, cx + 0.7, 1.35, cz + 0.6);
        for (const o of [[-0.8, -0.8], [0.8, -0.8], [0, 0.8]]) b.cyl(M.black, 0.08, 0.06, 0.8, cx + o[0], 0.4, cz + o[1]);
        break;
      case 'bed':
        b.box(M.wood, w, 0.45, h, cx, 0.3, cz); b.box(M.linen, w - 0.2, 0.25, h - 0.2, cx, 0.65, cz); b.box(M.velvet, w - 0.15, 0.08, h * 0.6, cx, 0.8, cz + h * 0.15);
        b.box(M.wood, w, 1.5, 0.18, cx, 0.75, f.y + 0.1);
        for (const o of [-0.6, 0.6]) b.box(M.linen, 0.9, 0.18, 0.5, cx + o, 0.85, f.y + 0.6);
        for (const sx of [-1, 1]) for (const sz of [-1, 1]) b.cyl(M.wood, 0.07, 0.07, 2.4, cx + sx * (w / 2 - 0.08), 1.2, cz + sz * (h / 2 - 0.08));
        break;
      case 'wardrobe':
        b.box(M.wood, w, 2.5, 0.85, cx, 1.25, cz); b.box(M.wood, w + 0.15, 0.12, 1, cx, 2.56, cz);
        b.box(M.black, 0.03, 2.2, 0.88, cx, 1.25, cz);
        for (const o of [-0.12, 0.12]) b.add(M.brass, new THREE.SphereGeometry(0.05, 8, 6), cx + o, 1.25, cz + 0.45);
        break;
      case 'stairs':
        for (let i = 0; i < 9; i++) {
          b.box(M.wood, w - 1.2, 0.22, 0.36, cx, 0.11 + i * 0.22, f.y + h - 0.2 - i * 0.33);
          b.box(M.velvet, 1.8, 0.02, 0.37, cx, 0.23 + i * 0.22, f.y + h - 0.2 - i * 0.33);
          b.box(M.plaster, w - 1.2, 0.22 * i || 0.01, 0.33, cx, 0.11 * i, f.y + h - 0.2 - i * 0.33);
        }
        for (const x of [f.x + 0.3, f.x + w - 0.3]) for (let i = 0; i < 9; i++) b.cyl(M.wood, 0.05, 0.05, 1, x, 0.6 + i * 0.22, f.y + h - 0.2 - i * 0.33, 6);
        break;
      case 'clock':
        b.box(M.wood, 0.7, 2.6, 0.55, cx, 1.3, cz); b.cyl(M.linen, 0.24, 0.24, 0.04, cx, 2.15, cz + 0.29, 18, Math.PI / 2);
        b.box(M.black, 0.02, 0.18, 0.02, cx, 2.22, cz + 0.32); b.cyl(M.brass, 0.14, 0.14, 0.03, cx, 1.0, cz + 0.29, 14, Math.PI / 2);
        break;
      case 'pillar':
        b.cyl(M.marble, 0.28, 0.34, WALL_H, cx, WALL_H / 2, cz, 16); b.box(M.marble, 0.85, 0.2, 0.85, cx, 0.1, cz); b.box(M.marble, 0.8, 0.18, 0.8, cx, WALL_H - 0.09, cz);
        break;
      case 'fountain':
        b.cyl(M.stone, 2, 2.1, 0.6, cx, 0.3, cz - 0.0, 22); b.cyl(M.water, 1.75, 1.75, 0.05, cx, 0.63, cz, 22);
        b.cyl(M.stone, 0.22, 0.35, 1.6, cx, 1.2, cz); b.cyl(M.stone, 0.75, 0.25, 0.3, cx, 2.05, cz, 16);
        break;
      case 'tree': {
        b.cyl(M.wood, 0.16, 0.34, 3.2, cx, 1.6, cz, 7);
        for (let i = 0; i < 6; i++) {
          const a = i * 1.9 + rnd(), y = 2.4 + i * 0.35;
          b.cyl(M.wood, 0.03, 0.09, 1.5, cx + Math.cos(a) * 0.55, y, cz + Math.sin(a) * 0.55, 5, Math.sin(a) * 0.9, -Math.cos(a) * 0.9);
          b.add(M.leaf, new THREE.IcosahedronGeometry(0.55 + rnd() * 0.45, 1), cx + Math.cos(a) * 1.05, y + 0.7, cz + Math.sin(a) * 1.05);
        }
        b.add(M.leaf, new THREE.IcosahedronGeometry(1.1, 1), cx, 4.6, cz);
        break;
      }
      case 'hedge':
        for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
          b.box(M.leaf, 0.98, 1.7, 0.8, f.x + i + 0.5, 0.85, f.y + j + 0.5);
          for (let k = 0; k < 5; k++) b.add(M.leaf, new THREE.IcosahedronGeometry(0.28 + rnd() * 0.12, 0), f.x + i + rnd(), 1.45 + rnd() * 0.3, f.y + j + 0.2 + rnd() * 0.6);
        }
        break;
      case 'grave':
        b.box(M.stone, 0.75, 1.0, 0.22, cx, 0.5, cz, (rnd() - 0.5) * 0.3); b.cyl(M.stone, 0.375, 0.375, 0.22, cx, 1.0, cz, 14, Math.PI / 2);
        b.box(M.stone, 0.9, 0.14, 0.9, cx, 0.07, cz + 0.1);
        break;
      default: break;
    }
  }
}

export function buildWorld(scene, game, M, quality) {
  const map = game.map, root = new THREE.Group(); scene.add(root);
  const glow = glowTexture(), flames = [];
  const addFloor = (type, mat) => { const m = new THREE.Mesh(floorGeometry(map, type), mat); m.receiveShadow = true; root.add(m); };
  addFloor(T.YARD, M.ground); addFloor(T.WOOD, M.floor); addFloor(T.MARBLE, M.marble); addFloor(T.COBBLE, M.cobble);

  const b = new Batch();
  buildWalls(b, M, map);
  buildFurniture(b, M, map, flames);
  // ковры
  for (const [x, y, w, h] of [[14.5, 13, 5, 2], [35.5, 13.5, 6, 5], [15, 25.5, 6, 4], [36, 25, 5, 3], [26, 27, 3, 7]]) {
    b.box(M.velvet, w, 0.012, h, x, 0.008, y); b.box(M.brass, w + 0.12, 0.006, h + 0.12, x, 0.004, y);
  }
  // настенные бра: каркас и огонёк
  const lampPos = map.lamps.map((l) => {
    const x = l.x + 0.5, z = l.y + 0.5, outside = l.x < 10 || l.x > 41 || l.y < 8 || l.y > 31;
    const y = outside ? 3.1 : 2.5;
    if (outside) { b.cyl(M.iron, 0.06, 0.1, y, x, y / 2, z, 8); b.box(M.iron, 0.34, 0.05, 0.34, x, y + 0.2, z); b.add(M.bulb, new THREE.SphereGeometry(0.11, 10, 8), x, y, z); } else { b.cyl(M.brass, 0.02, 0.02, WALL_H - y, x, y + (WALL_H - y) / 2, z, 5); b.cyl(M.brass, 0.3, 0.12, 0.12, x, y + 0.08, z, 10); b.add(M.bulb, new THREE.SphereGeometry(0.1, 10, 8), x, y - 0.03, z); }
    return new THREE.Vector3(x, y, z);
  });
  for (const [x, y, z, s] of flames) b.add(M.flame, new THREE.ConeGeometry(s * 0.14, s * 0.5, 6), x, y, z);
  // потолочные балки и крыша по периметру
  for (let x = 12; x <= 40; x += 4) b.box(M.wood, 0.22, 0.22, 23, x, WALL_H + 0.06, 20);
  for (const [w, d, x, z] of [[33.4, 0.9, 26, 7.9], [33.4, 0.9, 26, 32.1], [0.9, 25, 9.9, 20], [0.9, 25, 42.1, 20]]) b.box(M.roof, w, 0.22, d, x, WALL_H + 0.11, z);
  b.build(root, true);

  // потолок виден только снизу
  const ceil = new THREE.Mesh(new THREE.PlaneGeometry(31, 23), M.ceiling);
  ceil.rotation.x = Math.PI / 2; ceil.position.set(26, WALL_H + 0.2, 20); root.add(ceil);

  for (const p of lampPos) { const s = sprite(glow, 0xffa850, 1.6, 0.55); s.position.copy(p); root.add(s); }
  const flameSprites = flames.map(([x, y, z, s]) => { const sp = sprite(glow, 0xff8a30, s * 2.2, 0.7); sp.position.set(x, y + 0.05, z); root.add(sp); return sp; });

  // лунные лучи из окон и туман над садом
  const shaftMat = new THREE.MeshBasicMaterial({ color: 0x6f8fd0, transparent: true, opacity: 0.05, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide });
  const fog = [];
  if (quality > 0) {
    for (const [x, z, dx] of [[11, 11, 1], [11, 17, 1], [11, 23, 1], [11, 29, 1]]) {
      const g = new THREE.CylinderGeometry(0.35, 1.0, 4, 8, 1, true);
      const m = new THREE.Mesh(g, shaftMat); m.position.set(x + dx * 1.2, 1.35, z); m.rotation.z = dx * 0.75; root.add(m);
    }
    let seed = 3; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < (quality > 1 ? 46 : 22); i++) {
      let x, z;
      do { x = rnd() * map.W; z = rnd() * map.H; } while (x > 8 && x < 43 && z > 6 && z < 33);
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: 0x8fa3bd, transparent: true, opacity: 0.09, depthWrite: false }));
      s.scale.set(7 + rnd() * 6, 2.2 + rnd(), 1); s.position.set(x, 0.6 + rnd() * 0.5, z); s.userData.x = x; root.add(s); fog.push(s);
    }
  }

  // ---- интерактивные объекты ----
  const part = (fn, x, z) => { const g = new THREE.Group(); const bb = new Batch(); fn(bb); bb.build(g); g.position.set(x, 0, z); root.add(g); return g; };
  const gens = game.gens.map((gen) => {
    const g = part((bb) => {
      bb.box(M.iron, 1.0, 0.16, 0.8, 0, 0.08, 0);
      bb.box(M.rust, 0.8, 0.55, 0.62, 0, 0.45, 0, 0, 0.8);
      bb.cyl(M.rust, 0.24, 0.24, 0.7, -0.05, 0.86, 0, 12, 0, Math.PI / 2);
      bb.cyl(M.brass, 0.05, 0.05, 0.5, 0.3, 1.1, -0.18);
      for (const x of [-0.45, 0.45]) bb.cyl(M.iron, 0.03, 0.03, 1.3, x, 0.75, 0.36, 6);
    }, gen.x, gen.y);
    const pistons = [-0.24, 0, 0.24].map((x) => { const p = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.3, 10), M.iron); p.position.set(x, 1.1, 0.06); p.castShadow = true; g.add(p); return p; });
    const wheel = new THREE.Mesh(new THREE.TorusGeometry(0.24, 0.045, 8, 18), M.iron); wheel.position.set(0.47, 0.5, 0); wheel.rotation.y = Math.PI / 2; g.add(wheel);
    for (let i = 0; i < 3; i++) { const sp = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.46, 0.03), M.iron); sp.rotation.z = (i * Math.PI) / 3; wheel.add(sp); }
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 2.2, 6), M.iron); pole.position.set(-0.45, 1.6, -0.3); g.add(pole);
    const bulbMat = new THREE.MeshBasicMaterial({ color: 0x331a10 });
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.11, 10, 8), bulbMat); bulb.position.set(-0.45, 2.75, -0.3); g.add(bulb);
    const halo = sprite(glow, 0xffb050, 3.2, 0); halo.position.copy(bulb.position); g.add(halo);
    const smoke = [0, 1, 2].map(() => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: 0x777777, transparent: true, opacity: 0, depthWrite: false })); g.add(s); return s; });
    return { g, pistons, wheel, bulbMat, halo, smoke, light: new THREE.Vector3(gen.x - 0.45, 2.75, gen.y - 0.3) };
  });

  // доска: в стоящем виде прислонена к косяку, в упавшем перекрывает проём
  const pallets = game.pallets.map((p) => {
    const g = part((bb) => {
      for (const y of [-0.34, 0, 0.34]) bb.box(M.planks, 1.9, 0.27, 0.09, 0, y, 0, 0, 1.2);
      for (const x of [-0.75, 0, 0.75]) bb.box(M.planks, 0.16, 1.0, 0.07, x, 0, 0.08, 0, 1.2);
    }, p.x, p.y);
    const along = p.dx ? 0 : Math.PI / 2;
    const up = { x: p.x - p.dx * 0.86, y: 0.97, z: p.y - p.dy * 0.86, ry: along, rz: Math.PI / 2 };
    const down = { x: p.x, y: 0.55, z: p.y, ry: along, rz: 0 };
    return { g, up, down, t: 0 };
  });

  const hooks = game.hooks.map((h) => {
    part((bb) => {
      bb.cyl(M.iron, 0.35, 0.45, 0.2, 0, 0.1, -0.42);
      bb.box(M.wood, 0.2, 3.1, 0.2, 0, 1.55, -0.42);
      bb.box(M.wood, 0.14, 0.16, 0.75, 0, 3.0, -0.12);
      bb.cyl(M.rust, 0.025, 0.025, 0.4, 0, 2.72, 0.18, 6);
      bb.add(M.rust, new THREE.TorusGeometry(0.13, 0.03, 6, 14, Math.PI * 1.45), 0, 2.42, 0.18, Math.PI / 2, 0, Math.PI * 0.8);
    }, h.x, h.y);
    const s = sprite(glow, 0xff2020, 2.6, 0); s.position.set(h.x, 2.6, h.y); root.add(s);
    return s;
  });

  const chests = game.chests.map((c) => {
    const g = part((bb) => { bb.box(M.wood, 0.9, 0.5, 0.6, 0, 0.25, 0); for (const x of [-0.3, 0.3]) bb.box(M.brass, 0.07, 0.52, 0.62, x, 0.26, 0); }, c.x, c.y);
    const lid = new THREE.Group(); lid.position.set(0, 0.5, -0.3); g.add(lid);
    const l = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.18, 0.62), M.wood); l.position.set(0, 0.09, 0.3); l.castShadow = true; lid.add(l);
    const lock = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.16, 0.05), M.brass); lock.position.set(0, 0, 0.63); lid.add(lock);
    return lid;
  });

  const gates = game.gates.map((gt) => {
    const g = new THREE.Group(); g.position.set(gt.x, 0, gt.y); root.add(g);
    const bb = new Batch();
    for (const x of [-1.9, 1.9]) { bb.box(M.brick, 0.75, 3.4, 0.9, x, 1.7, 0); bb.add(M.stone, new THREE.SphereGeometry(0.34, 12, 8), x, 3.65, 0); }
    bb.box(M.iron, 4.6, 0.2, 0.25, 0, 3.3, 0);
    bb.box(M.rust, 0.35, 0.9, 0.3, 1.9, 1.3, -gt.ey * 0.6);
    bb.build(g);
    const leaves = [-1, 1].map((side) => {
      const leaf = new THREE.Group(); leaf.position.set(side * 1.55, 0, 0); g.add(leaf);
      const lb = new Batch();
      for (let i = 0; i < 6; i++) { lb.cyl(M.iron, 0.04, 0.04, 2.8, -side * (0.12 + i * 0.27), 1.45, 0, 6); lb.cyl(M.iron, 0, 0.08, 0.22, -side * (0.12 + i * 0.27), 2.96, 0, 4); }
      for (const y of [0.3, 1.5, 2.6]) lb.box(M.iron, 1.55, 0.1, 0.08, -side * 0.77, y, 0);
      lb.build(leaf);
      return { leaf, side };
    });
    const lamp = sprite(glow, 0xff3020, 1.2, 0.8); lamp.position.set(1.9, 2.2, -gt.ey * 0.75); g.add(lamp);
    return { leaves, lamp, t: 0 };
  });

  return {
    root, lampPos, flames, flameSprites,
    update(dt, time) {
      flameSprites.forEach((s, i) => { s.material.opacity = 0.55 + Math.sin(time * 11 + i * 3) * 0.12 + Math.sin(time * 23 + i) * 0.07; });
      fog.forEach((s, i) => { s.position.x = s.userData.x + Math.sin(time * 0.1 + i) * 2; });
      game.gens.forEach((gen, i) => {
        const v = gens[i], on = gen.done || gen.workers > 0;
        const rate = gen.done ? 14 : 5 + gen.p * 9;
        v.pistons.forEach((p, k) => { p.position.y = 1.1 + (on ? Math.sin(time * rate + k * 2.1) * 0.09 : 0); });
        if (on) v.wheel.rotation.x += dt * rate * 0.6;
        v.g.position.y = on ? Math.sin(time * 37 + i) * 0.006 : 0;
        v.bulbMat.color.setHex(gen.done ? 0xffe2a0 : gen.workers ? 0x996030 : 0x331a10);
        v.halo.material.opacity = gen.done ? 0.85 : gen.workers ? 0.25 : 0;
        v.smoke.forEach((s, k) => {
          const q = (time * 0.45 + k / 3) % 1;
          s.position.set(0.3 + q * 0.2, 1.4 + q * 1.3, -0.18); s.scale.setScalar(0.25 + q * 0.8);
          s.material.opacity = gen.regress || on ? 0.35 * (1 - q) : 0;
          s.material.color.setHex(gen.regress ? 0x2a2626 : 0x8a8a8a);
        });
      });
      game.pallets.forEach((p, i) => {
        const v = pallets[i];
        v.g.visible = p.state !== 'broken';
        v.t = Math.max(0, Math.min(1, v.t + (p.state === 'down' ? dt * 4 : -dt * 4)));
        const k = v.t * v.t;
        v.g.position.set(v.up.x + (v.down.x - v.up.x) * k, v.up.y + (v.down.y - v.up.y) * k, v.up.z + (v.down.z - v.up.z) * k);
        v.g.rotation.set(0, v.up.ry, v.up.rz + (v.down.rz - v.up.rz) * k);
      });
      game.hooks.forEach((h, i) => { hooks[i].material.opacity = h.who ? 0.5 + Math.sin(time * 6) * 0.25 : 0; });
      game.chests.forEach((c, i) => { chests[i].rotation.x += ((c.open ? -1.9 : 0) - chests[i].rotation.x) * Math.min(1, dt * 6); });
      game.gates.forEach((gt, i) => {
        const v = gates[i];
        v.t = Math.max(0, Math.min(1, v.t + (gt.open ? dt * 0.8 : 0)));
        v.leaves.forEach(({ leaf, side }) => { leaf.rotation.y = side * v.t * 1.8 * (gt.ey < 0 ? -1 : 1); });
        const powered = game.gensDone >= 5;
        v.lamp.material.color.setHex(gt.open ? 0x40ff70 : powered ? 0xffd030 : 0xff3020);
      });
    },
    gens,
  };
}

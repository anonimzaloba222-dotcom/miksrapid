import { visibleChunks } from './geometry.js';
// The frame graph.
import { createProgram, texture, framebuffer, target, disposeTarget, bindTex } from './gl.js';
import { perspective, ortho, viewFromBasis, mul, invert, cameraBasis, halton, sub, cross, normalize, dot, scale, add } from './math.js';
import { FULLSCREEN_VS } from './shaders/common.js';
import { SCENE_VS, SCENE_FS, SHADOW_FS, GLASS_FS, SKY_FS, SUNBAKE_VS, SUNBAKE_FS, DILATE_FS } from './shaders/scene.js';
import * as S from './shaders/screen.js';
import { CHAR_VS, CHAR_FS, CHAR_DEPTH_VS, CHAR_DEPTH_FS } from './shaders/character.js';

// 'phone' is the default on touch devices: sharp first, cheap effects. 'low' is the fallback. The first four load-time limits only apply when the page is (re)loaded.
export const QUALITY = {
  low: { name: 'low', texSize: 512, lightmapSize: 2048, decalSize: 2048, aniso: 4, parallel: 2,
    shadow: 2048, pcf: 4, blocker: 4, vol: 6, ao: 0, motes: 0, bloom: 3, maxScale: 0.85, minScale: 0.7, maxPixels: 0.6e6, dpr: 1.5, lightPost: true, prefilter: 64, bakeSun: true, lite: true },
  phone: { name: 'phone', texSize: 1024, lightmapSize: 4096, decalSize: 4096, aniso: 4, parallel: 2,
    shadow: 3072, pcf: 5, blocker: 3, vol: 10, ao: 0, motes: 600, bloom: 5, maxScale: 1.0, minScale: 0.85, maxPixels: 2.2e6, dpr: 2.25, lightPost: true, prefilter: 64, bakeSun: true },
  medium: { name: 'medium', texSize: 1024, lightmapSize: 4096, decalSize: 4096, aniso: 8, parallel: 4,
    shadow: 3072, pcf: 14, blocker: 10, vol: 24, ao: 10, motes: 2600, bloom: 7, maxScale: 1.0, minScale: 0.5, maxPixels: 1.7e6, dpr: 1.5, lightPost: false, prefilter: 128 },
  high: { name: 'high', texSize: 1024, lightmapSize: 4096, decalSize: 4096, aniso: 8, parallel: 4,
    shadow: 4096, pcf: 24, blocker: 14, vol: 40, ao: 14, motes: 4200, bloom: 7, maxScale: 1.0, minScale: 0.5, maxPixels: 3.0e6, dpr: 1.5, lightPost: false, prefilter: 160 },
};
const NEAR = 0.06, FAR = 400;
const NO_BLOBS = new Float32Array(12);
const DAMP_LAYERS = ['concrete_floor', 'tile_dirty', 'dirt'];
export const LAYER_ORDER = ['brick_red', 'brick_painted', 'plaster_peeling', 'plaster_dirty', 'concrete_floor', 'concrete_wall',
  'concrete_ceiling', 'wood_floor', 'wood_planks', 'rust_metal', 'painted_metal', 'fabric_mattress', 'fabric_nylon',
  'fabric_sofa', 'cardboard', 'paper_litter', 'rubble', 'dirt', 'tile_dirty', 'plastic', 'charred', 'leaf',
  'ground_exterior', 'facade_exterior'];

export class Renderer {
  constructor(gl, assets, quality = 'high') {
    this.gl = gl;
    this.assets = assets;
    const M = assets.manifest;
    this.sunDir = normalize(M.sun.dir);
    this.sunE = M.sun.irradiance;
    this.frame = 0;
    this.time = 0;
    this.reset = true;
    this.scale = 1;
    this.debug = 0;
    this.density = 0.018;   // airborne dust, per metre
    this.fsVao = gl.createVertexArray();
    this.layerFlags = new Int32Array(32);
    (M.materials || LAYER_ORDER).forEach((n, i) => { if (i < 32 && DAMP_LAYERS.includes(n)) this.layerFlags[i] = 1; });

    const cmp = gl.createSampler();
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE], [gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL]]) gl.samplerParameteri(cmp, k, v);
    this.cmpSampler = cmp;

    this.noise = this.makeNoise3D();
    this.dirt = this.makeLensDirt();
    this.buildPrograms(quality);
    this.character = null;
    this.makeCharShadow(1);
    this.prefilterProbes();
    this.bakeShadow();
    this.lumT = target(gl, 64, 64, { levels: 7 });
    gl.bindTexture(gl.TEXTURE_2D, this.lumT.tex);
    gl.generateMipmap(gl.TEXTURE_2D);
    this.adapt = [target(gl, 1, 1, { filter: gl.NEAREST }), target(gl, 1, 1, { filter: gl.NEAREST })];
  }

  buildPrograms(quality) {
    const gl = this.gl;
    const Q = this.quality = QUALITY[quality] || QUALITY.high;
    const defs = { PCF_SAMPLES: Q.pcf, BLOCKER_SAMPLES: Q.blocker, VOL_STEPS: Q.vol, AO_SAMPLES: Math.max(1, Q.ao), PREFILTER_SAMPLES: Q.prefilter };
    for (const p of Object.values(this.prog || {})) gl.deleteProgram(p.program);
    const fs = (src, label, extra = {}) => createProgram(gl, FULLSCREEN_VS, src, { ...defs, ...extra }, label);
    const sc = (frag, label, extra = {}) => createProgram(gl, SCENE_VS, frag, { ...defs, ...(Q.lite ? { LITE: 1 } : {}), ...(Q.bakeSun ? { SUN_BAKED: 1 } : {}), ...extra }, label);
    this.prog = {
      opaque: sc(SCENE_FS, 'opaque'), cutout: sc(SCENE_FS, 'cutout', { CUTOUT: 1 }), decal: sc(SCENE_FS, 'decal', { DECAL: 1 }),
      glass: sc(GLASS_FS, 'glass'), depth: sc(SHADOW_FS, 'depth'), depthCut: sc(SHADOW_FS, 'depthCut', { CUTOUT: 1 }),
      sky: fs(SKY_FS, 'sky'), ao: fs(S.AO_FS, 'ao'), volume: fs(S.VOLUME_FS, 'volume'),
      composite: fs(S.COMPOSITE_FS, 'composite', Q.ao ? { LO: '-1', HI: 2 } : { LO: 0, HI: 1, NO_AO: 1 }),
      motes: createProgram(gl, S.MOTES_VS, S.MOTES_FS, {}, 'motes'),
      taa: fs(S.TAA_FS, 'taa'), copy: fs(S.COPY_FS, 'copy'), down: fs(S.DOWN_FS, 'down'), up: fs(S.UP_FS, 'up'),
      lum: fs(S.LUM_FS, 'lum'), adapt: fs(S.ADAPT_FS, 'adapt'), final: fs(S.FINAL_FS, 'final', Q.lightPost ? { LIGHT_POST: 1 } : {}),
      prefilter: fs(S.PREFILTER_FS, 'prefilter'),
      char: createProgram(gl, CHAR_VS, CHAR_FS, { ...defs, PCF_SAMPLES: Math.min(8, Q.pcf), BLOCKER_SAMPLES: Math.min(6, Q.blocker) }, 'char'),
      charDepth: createProgram(gl, CHAR_DEPTH_VS, CHAR_DEPTH_FS, {}, 'charDepth'),
      sunBake: createProgram(gl, SUNBAKE_VS, SUNBAKE_FS, { ...defs, PCF_SAMPLES: 16, BLOCKER_SAMPLES: 8 }, 'sunBake'),
      dilate: fs(DILATE_FS, 'dilate'),
    };
  }

  setQuality(q) {
    this.buildPrograms(q);
    this.bakeShadow();
    this.width = 0; // forces targets to be rebuilt
    this.reset = true;
  }

  makeCharShadow(res) {
    const gl = this.gl;
    if (this.charMap) { gl.deleteTexture(this.charMap.tex); gl.deleteFramebuffer(this.charMap.fb); }
    gl.activeTexture(gl.TEXTURE10);
    const tex = texture(gl, { w: res, h: res, internal: gl.DEPTH_COMPONENT24, filter: gl.NEAREST });
    const fb = framebuffer(gl, null, tex);
    gl.clearDepth(1); gl.depthMask(true); gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.bindTexture(gl.TEXTURE_2D, null);
    this.charMap = { tex, fb, res, mat: new Float32Array(16) };
  }

  // the survivor seen from the sun, redrawn every frame into a small map that follows them
  drawCharShadow() {
    const gl = this.gl, ch = this.character;
    const res = this.quality.lightPost ? 512 : 1024;
    if (this.charMap.res !== res) this.makeCharShadow(res);
    const L = this.sunDir, right = normalize(cross([0, 1, 0], L)), up = cross(L, right);
    const center = [ch.pos[0], ch.pos[1] + 0.9, ch.pos[2]];
    this.charMap.mat = mul(ortho(-1.25, 1.25, -1.25, 1.25, -2.5, 2.5), viewFromBasis(center, right, up, L));
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.charMap.fb);
    gl.viewport(0, 0, res, res);
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.LEQUAL);
    gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
    gl.clear(gl.DEPTH_BUFFER_BIT);
    ch.drawDepth(this.prog.charDepth, this.charMap.mat);
  }

  inView(m, p, r) {
    for (const [row, sign] of [[0, 1], [0, -1], [1, 1], [1, -1], [2, 1]]) {
      const a = [0, 1, 2, 3].map(c => m[c * 4 + 3] + sign * m[c * 4 + row]);
      if (a[0] * p[0] + a[1] * p[1] + a[2] * p[2] + a[3] < -r * Math.hypot(a[0], a[1], a[2])) return false;
    }
    return true;
  }

  makeValueNoise() {
    const gl = this.gl, n = 32, data = new Uint8Array(n * n * n);
    let seed = 7654321;
    for (let i = 0; i < data.length; i++) data[i] = (seed = (Math.imul(seed, 1103515245) + 12345) >>> 0) >>> 24;
    const t = gl.createTexture();
    gl.activeTexture(gl.TEXTURE14);
    gl.bindTexture(gl.TEXTURE_3D, t);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.R8, n, n, n, 0, gl.RED, gl.UNSIGNED_BYTE, data);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
      [gl.TEXTURE_WRAP_S, gl.REPEAT], [gl.TEXTURE_WRAP_T, gl.REPEAT], [gl.TEXTURE_WRAP_R, gl.REPEAT]]) gl.texParameteri(gl.TEXTURE_3D, k, v);
    return t;
  }

  makeNoise3D() {
    const gl = this.gl, n = 32, data = new Uint8Array(n * n * n);
    let seed = 1234567;
    const rnd = () => (seed = (Math.imul(seed, 1103515245) + 12345) >>> 0) / 4294967296;
    const lattice = Float32Array.from({ length: 512 }, rnd);
    const at = (x, y, z) => lattice[(x & 7) + (y & 7) * 8 + (z & 7) * 64];
    const L = (p, q, t) => p + (q - p) * t;
    for (let z = 0; z < n; z++) for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const fx = x / 4, fy = y / 4, fz = z / 4, ix = fx | 0, iy = fy | 0, iz = fz | 0, a = fx - ix, b = fy - iy, c = fz - iz;
      const v = L(L(L(at(ix, iy, iz), at(ix + 1, iy, iz), a), L(at(ix, iy + 1, iz), at(ix + 1, iy + 1, iz), a), b),
        L(L(at(ix, iy, iz + 1), at(ix + 1, iy, iz + 1), a), L(at(ix, iy + 1, iz + 1), at(ix + 1, iy + 1, iz + 1), a), b), c);
      data[z * n * n + y * n + x] = Math.round(255 * (v * 0.75 + rnd() * 0.25));
    }
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_3D, t);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.R8, n, n, n, 0, gl.RED, gl.UNSIGNED_BYTE, data);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.REPEAT], [gl.TEXTURE_WRAP_T, gl.REPEAT], [gl.TEXTURE_WRAP_R, gl.REPEAT]]) gl.texParameteri(gl.TEXTURE_3D, k, v);
    return t;
  }

  makeLensDirt() {
    const gl = this.gl, c = document.createElement('canvas');
    c.width = 512; c.height = 288;
    const g = c.getContext('2d');
    g.fillStyle = '#000'; g.fillRect(0, 0, 512, 288);
    g.globalCompositeOperation = 'lighter';
    let seed = 42;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 240; i++) {
      const x = rnd() * 512, y = rnd() * 288, r = 2 + Math.pow(rnd(), 4) * 34, a = 0.05 + rnd() * 0.22;
      const gr = g.createRadialGradient(x, y, 0, x, y, r);
      gr.addColorStop(0, `rgba(255,240,215,${a * 0.6})`);
      gr.addColorStop(0.75, `rgba(255,230,200,${a})`);
      gr.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = gr; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
    }
    g.lineWidth = 1;
    for (let i = 0; i < 30; i++) { // smears and hairline scratches
      const x = rnd() * 512, y = rnd() * 288;
      g.strokeStyle = `rgba(255,235,205,${0.05 + rnd() * 0.12})`;
      g.beginPath(); g.moveTo(x, y); g.quadraticCurveTo(x + rnd() * 60 - 30, y + rnd() * 60 - 30, x + rnd() * 90 - 45, y + rnd() * 40 - 20); g.stroke();
    }
    const t = texture(gl, { w: 512, h: 288, internal: gl.RGBA8 });
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, c);
    return t;
  }

  // GGX-prefiltered roughness mips and a small irradiance map for every probe.
  prefilterProbes() {
    const gl = this.gl, probes = this.assets.probes;
    const n = Math.max(1, probes.length);
    const W = this.quality.lightPost ? 256 : 512;
    const make = (w, h, levels) => {
      const t = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D_ARRAY, t);
      gl.texStorage3D(gl.TEXTURE_2D_ARRAY, levels, gl.RGBA16F, w, h, n);
      gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_MIN_FILTER, levels > 1 ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_WRAP_S, gl.REPEAT);
      gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return t;
    };
    this.probeSpec = make(W, W / 2, 6);
    this.probeIrr = make(32, 16, 1);
    const fb = gl.createFramebuffer();
    const p = this.prog.prefilter.use();
    gl.bindVertexArray(this.fsVao);
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
    const ambient = [0, 0, 0];
    for (let i = 0; i < probes.length; i++) {
      bindTex(gl, 0, probes[i].source);
      const draw = (tex, level, w, h, uniforms) => {
        gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
        gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, tex, level, i);
        gl.viewport(0, 0, w, h);
        p.set(uniforms);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      };
      for (let m = 0; m < 6; m++) draw(this.probeSpec, m, W >> m, (W / 2) >> m, { uSrc: 0, uRough: m / 5, uDiffuse: 0 });
      draw(this.probeIrr, 0, 32, 16, { uSrc: 0, uDiffuse: 1 });
      const px = new Float32Array(32 * 16 * 4);
      gl.readPixels(0, 0, 32, 16, gl.RGBA, gl.FLOAT, px);
      for (let k = 0; k < px.length; k += 4) for (let c = 0; c < 3; c++) ambient[c] += px[k + c] / (512 * probes.length);
      gl.deleteTexture(probes[i].source);
      gl.flush();
    }
    this.ambient = ambient;
    gl.deleteFramebuffer(fb);
  }

  shadowBounds() {
    const M = this.assets.manifest;
    const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
    const grow = (a, b) => { for (let i = 0; i < 3; i++) { lo[i] = Math.min(lo[i], a[i]); hi[i] = Math.max(hi[i], b[i]); } };
    for (const p of M.probes || []) grow(p.boxMin, p.boxMax);
    if (lo[0] > hi[0]) for (const c of M.colliders) grow(c.slice(0, 3), c.slice(3, 6));
    if (lo[0] > hi[0]) grow([-20, -2, -20], [20, 10, 20]);
    return { lo: lo.map(v => v - 3), hi: hi.map(v => v + 3) };
  }

  bakeShadow() {
    const gl = this.gl;
    const res = Math.min(this.quality.shadow, gl.getParameter(gl.MAX_TEXTURE_SIZE));
    if (this.shadow) { gl.deleteTexture(this.shadow.tex); gl.deleteFramebuffer(this.shadow.fb); }
    gl.activeTexture(gl.TEXTURE0);
    const tex = texture(gl, { w: res, h: res, internal: gl.DEPTH_COMPONENT32F, filter: gl.NEAREST });
    const fb = framebuffer(gl, null, tex);

    const { lo, hi } = this.shadowBounds();
    const L = this.sunDir;
    const right = normalize(cross([0, 1, 0], L));
    const up = cross(L, right);
    const center = scale(add(lo, hi), 0.5);
    const view = viewFromBasis(center, right, up, L);
    let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9, z0 = 1e9, z1 = -1e9;
    for (let i = 0; i < 8; i++) {
      const d = sub([i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]], center);
      const x = dot(d, right), y = dot(d, up), z = dot(d, L);
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); z0 = Math.min(z0, z); z1 = Math.max(z1, z);
    }
    const nearD = -(z1 + 60), farD = -z0 + 5; // keep occluders far up-sun
    const mat = mul(ortho(x0, x1, y0, y1, nearD, farD), view);
    this.shadow = { tex, fb, mat, size: [x1 - x0, y1 - y0, farD - nearD], texel: 1 / res };

    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.viewport(0, 0, res, res);
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.LEQUAL);
    gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
    gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT);
    for (const [name, prog] of [['opaque', this.prog.depth], ['cutout', this.prog.depthCut]]) {
      const m = this.assets.meshes[name];
      if (!m) continue;
      prog.use().set({ uViewProj: mat, uAlbedo: 0 });
      bindTex(gl, 0, this.assets.albedo, gl.TEXTURE_2D_ARRAY);
      gl.bindVertexArray(m.vao);
      if (m.chunks) gl.drawElements(gl.TRIANGLES, m.count, gl.UNSIGNED_INT, 0);
      else gl.drawArrays(gl.TRIANGLES, 0, m.count);
    }
    gl.flush();
    this.bakeSunVisibility();
  }

  bakeSunVisibility() {
    const gl = this.gl, Q = this.quality;
    if (this.sunVis) { gl.deleteTexture(this.sunVis); this.sunVis = null; }
    if (!Q.bakeSun) return;
    const res = Math.min(Q.lightmapSize, this.assets.manifest.lightmap.width, gl.getParameter(gl.MAX_TEXTURE_SIZE));
    gl.activeTexture(gl.TEXTURE0);
    const a = target(gl, res, res, { internal: gl.R8 }), b = target(gl, res, res, { internal: gl.R8 });
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, a.fb);
    gl.viewport(0, 0, res, res);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    bindTex(gl, 7, this.shadow.tex, gl.TEXTURE_2D, this.cmpSampler);
    bindTex(gl, 8, this.shadow.tex);
    this.prog.sunBake.use().set({ uShadow: 7, uShadowRaw: 8, uShadowMat: this.shadow.mat, uShadowSize: this.shadow.size,
      uShadowTexel: this.shadow.texel, uSunTan: 0.022, uSunDir: this.sunDir });
    const CHUNK = 30000; // small submissions keep slow GPUs clear of the driver watchdog
    for (const mode of [gl.POINTS, gl.TRIANGLES]) {
      for (const name of ['opaque', 'cutout']) {
        const m = this.assets.meshes[name];
        if (!m) continue;
        gl.bindVertexArray(m.vao);
        const total = mode === gl.POINTS && m.chunks ? m.unique : m.count;
        for (let at = 0; at < total; at += CHUNK) {
          const n = Math.min(CHUNK, total - at);
          if (mode === gl.TRIANGLES && m.chunks) gl.drawElements(mode, n, gl.UNSIGNED_INT, at * 4);
          else gl.drawArrays(mode, at, n);
          gl.flush();
        }
      }
    }
    gl.bindVertexArray(this.fsVao);
    this.prog.dilate.use().set({ uSrc: 0 });
    for (const [from, to] of [[a, b], [b, a]]) {
      bindTex(gl, 0, from.tex);
      this.fullscreen(to.fb, res, res);
    }
    bindTex(gl, 0, null);
    this.sunVis = a.tex;
    gl.deleteFramebuffer(a.fb);
    disposeTarget(gl, b);
    gl.flush();
  }

  resize(outW, outH) {
    const gl = this.gl, Q = this.quality;
    let s = 1;
    if (!this.direct) s = this.scale * Q.maxScale * Math.min(1, Math.sqrt(Q.maxPixels / (outW * outH)));
    const w = Math.max(64, Math.round(outW * s / 2) * 2), h = Math.max(64, Math.round(outH * s / 2) * 2);
    const sameOut = outW === this.outW && outH === this.outH;
    this.outW = outW; this.outH = outH;
    if (w === this.width && h === this.height && sameOut) return;
    // with upscaling the history and everything after it live at screen resolution
    const pw = Q.upscale ? outW : w, ph = Q.upscale ? outH : h;
    this.width = w; this.height = h;
    const t = this.targets;
    if (t) {
      for (const x of [t.scene, t.comp, t.disp, t.ao, t.vol, ...t.hist, ...t.bloom]) disposeTarget(gl, x);
      gl.deleteTexture(t.depth);
    }
    gl.activeTexture(gl.TEXTURE15);
    const depth = texture(gl, { w, h, internal: gl.DEPTH_COMPONENT32F, filter: gl.NEAREST });
    const lean = { internal: gl.R11F_G11F_B10F };   // half the bandwidth; same picture
    // the scene's alpha is only read by ambient occlusion
    const color = texture(gl, { w, h, internal: Q.ao ? gl.RGBA16F : gl.R11F_G11F_B10F });
    const scene = { tex: color, fb: framebuffer(gl, color, depth), w, h };
    const hw = w >> 1, hh = h >> 1;
    const bloom = [];
    for (let i = 0, bw = hw, bh = hh; i < Q.bloom && bw >= 4 && bh >= 4; i++, bw >>= 1, bh >>= 1) bloom.push(target(gl, bw, bh, lean));
    this.targets = {
      scene, depth, comp: target(gl, w, h, lean), disp: target(gl, pw, ph, lean), ao: target(gl, hw, hh, { filter: gl.NEAREST }),
      vol: Q.ao ? target(gl, hw, hh) : target(gl, hw >> 1, hh >> 1), hist: [target(gl, pw, ph, lean), target(gl, pw, ph, lean)], bloom,
    };
    gl.bindTexture(gl.TEXTURE_2D, null);
    this.reset = true;
  }

  camera(cam) {
    const aspect = this.outW / this.outH;
    // keep a wide body-cam field of view on any aspect ratio
    const tanH = Math.tan((cam.fov || (cam.bodycam ? 106 : 90)) * Math.PI / 360);
    let tanV = Math.min(Math.max(tanH / aspect, Math.tan((cam.fov ? 23 : 27) * Math.PI / 180)), Math.tan(44 * Math.PI / 180));
    if (cam.bodycam) tanV *= 1.04;
    const fovy = 2 * Math.atan(tanV);
    const b = cameraBasis(cam.yaw, cam.pitch, cam.roll);
    const view = viewFromBasis(cam.pos, b.right, b.up, b.back);
    const proj = perspective(fovy, aspect, NEAR, FAR);
    const viewProj = mul(proj, view);
    const i = (this.frame % 16) + 1;
    const jx = (halton(i, 2) - 0.5) / this.width, jy = (halton(i, 3) - 0.5) / this.height;
    const jp = new Float32Array(proj);
    if (!this.quality.noTaa) { jp[8] = -jx * 2; jp[9] = -jy * 2; }
    const jitViewProj = mul(jp, view);
    return { aspect, tanV, b, viewProj, jitViewProj, inv: invert(jitViewProj), invClean: invert(viewProj), jitter: [jx, jy] };
  }

  sceneUniforms(C, cam) {
    const M = this.assets.manifest, P = this.assets.probes, sh = this.shadow;
    const pos = new Float32Array(18), mn = new Float32Array(18), mx = new Float32Array(18);
    P.forEach((p, i) => { pos.set(p.pos, i * 3); mn.set(p.boxMin, i * 3); mx.set(p.boxMax, i * 3); });
    return {
      uViewProj: C.jitViewProj, uCamPos: cam.pos, uSunDir: this.sunDir, uSunE: this.sunE, uFrame: this.frame % 64,
      uAlbedo: 0, uNormalMap: 1, uOrm: 2, uDecals: 3, uLightmap: 4, uProbeSpec: 5, uProbeIrr: 6, uShadow: 7, uShadowRaw: 8, uNoise: 9, uValue: 14, uSunVis: 15,
      uShadowMat: sh.mat, uShadowSize: sh.size, uShadowTexel: sh.texel, uSunTan: 0.022,
      uProbeCount: P.length, uProbePos: pos, uProbeMin: mn, uProbeMax: mx, uLayerFlags: this.layerFlags,
      uTorch: cam.torch, uTorchPos: cam.torchPos || add(add(cam.pos, scale(C.b.right, 0.18)), scale(C.b.up, -0.2)), uTorchDir: C.b.fwd,
      uCharShadow: 10, uCharMat: this.charMap.mat, uBlob: this.character ? this.character.blobs : NO_BLOBS,
      uSkyZenith: M.sky.zenith, uSkyHorizon: M.sky.horizon, uSkyGround: M.sky.ground, uSkyStrength: M.sky.strength,
      uDebug: this.debug, uTime: this.time, uNear: NEAR, uFar: FAR,
    };
  }

  bindSceneTextures() {
    const gl = this.gl, A = this.assets;
    bindTex(gl, 0, A.albedo, gl.TEXTURE_2D_ARRAY);
    bindTex(gl, 1, A.normal, gl.TEXTURE_2D_ARRAY);
    bindTex(gl, 2, A.orm, gl.TEXTURE_2D_ARRAY);
    bindTex(gl, 3, A.decals);
    bindTex(gl, 4, A.lightmap);
    bindTex(gl, 5, this.probeSpec, gl.TEXTURE_2D_ARRAY);
    bindTex(gl, 6, this.probeIrr, gl.TEXTURE_2D_ARRAY);
    bindTex(gl, 7, this.shadow.tex, gl.TEXTURE_2D, this.cmpSampler);
    bindTex(gl, 8, this.shadow.tex);
    bindTex(gl, 9, this.noise, gl.TEXTURE_3D);
    if (this.sunVis) bindTex(gl, 15, this.sunVis);
    bindTex(gl, 14, this.valueNoise ||= this.makeValueNoise(), gl.TEXTURE_3D);
  }

  fullscreen(fb, w, h) {
    const gl = this.gl;
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.viewport(0, 0, w, h);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  // cam: {pos, yaw, pitch, roll, bodycam, torch, skew, shutter, fade}
  render(cam, dt, out) {
    const gl = this.gl, T = this.targets, P = this.prog, Q = this.quality;
    this.time += dt;
    const C = this.camera(cam);
    const prevVP = this.prevViewProj && !this.reset ? this.prevViewProj : C.viewProj;

    // unbind last frame's screen textures so nothing is both read and written
    for (let u = 10; u <= 15; u++) bindTex(gl, u, null);

    const ch = this.character;
    const chMid = ch && [ch.pos[0], ch.pos[1] + 0.9, ch.pos[2]];
    // nothing is skinned while neither the body nor its shadow can be on screen
    const chShadow = ch && this.inView(C.viewProj, chMid, 4);
    const chSeen = chShadow && this.inView(C.viewProj, chMid, 1.3);
    if (chShadow) this.drawCharShadow();
    const U = this.sceneUniforms(C, cam);

    // 1. geometry
    this.bindSceneTextures();
    bindTex(gl, 10, this.charMap.tex, gl.TEXTURE_2D, this.cmpSampler);
    gl.bindFramebuffer(gl.FRAMEBUFFER, T.scene.fb);
    gl.viewport(0, 0, T.scene.w, T.scene.h);
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.LEQUAL);
    gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const draw = name => {
      const m = this.assets.meshes[name];
      if (!m) return;
      P[name].use().set(U);
      gl.bindVertexArray(m.vao);
      if (!m.chunks) { gl.drawArrays(gl.TRIANGLES, 0, m.count); return; }
      for (const c of visibleChunks(m.chunks, C.jitViewProj, cam.pos)) gl.drawElements(gl.TRIANGLES, c.count, gl.UNSIGNED_INT, c.first * 4);
    };
    draw('opaque');
    draw('cutout');
    if (chSeen) ch.draw(P.char.use().set({ ...U, uCharShadow: 10, uFeet: ch.pos[1] }), cam.firstPerson);
    // sky fills what is left
    gl.depthMask(false);
    gl.bindVertexArray(this.fsVao);
    P.sky.use().set({ ...U, uInvViewProj: C.inv });
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    // decals and glass
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE);
    gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-2, -4);
    draw('decal');
    gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE_MINUS_SRC_ALPHA);
    draw('glass');
    gl.disable(gl.BLEND); gl.disable(gl.DEPTH_TEST);
    gl.bindVertexArray(this.fsVao);

    // 2. ambient occlusion and 3. sun shafts, half resolution
    bindTex(gl, 10, T.depth);
    if (Q.ao) {
      P.ao.use().set({ uDepth: 10, uProjScale: [C.tanV * C.aspect, C.tanV], uFrame: this.frame % 64, uNear: NEAR, uFar: FAR });
      this.fullscreen(T.ao.fb, T.ao.w, T.ao.h);
    }
    // 4. composite, skipped when there is nothing to add to the scene
    const composite = Q.ao || !Q.noVol;
    if (composite) {
      if (!Q.noVol) {
        P.volume.use().set({ ...U, uDepth: 10, uInvViewProj: C.inv, uDensity: this.density, uAmbient: this.ambient });
        this.fullscreen(T.vol.fb, T.vol.w, T.vol.h);
      } else {
        gl.bindFramebuffer(gl.FRAMEBUFFER, T.vol.fb);
        gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
      }
      bindTex(gl, 11, T.scene.tex); bindTex(gl, 12, T.ao.tex); bindTex(gl, 13, T.vol.tex);
      P.composite.use().set({ uDepth: 10, uColor: 11, uAo: 12, uVol: 13, uAoStrength: 1.35, uNear: NEAR, uFar: FAR });
      this.fullscreen(T.comp.fb, T.comp.w, T.comp.h);
      bindTex(gl, 12, null); bindTex(gl, 13, null);
    }
    let image = composite ? T.comp : T.scene;

    // 5. temporal anti-aliasing
    if (!Q.noTaa) {
      const h0 = T.hist[this.frame & 1], h1 = T.hist[(this.frame & 1) ^ 1];
      bindTex(gl, 11, image.tex); bindTex(gl, 12, h0.tex);
      P.taa.use().set({ uCurrent: 11, uHistory: 12, uDepth: 10, uInvViewProj: C.inv, uPrevViewProj: prevVP, uJitterUv: C.jitter, uReset: this.reset ? 1 : 0 });
      this.fullscreen(h1.fb, h1.w, h1.h);
      image = h1;
    }

    // 6. dust motes on top of the resolved image (on a copy, so they do not smear through the history)
    if (Q.motes) {
      bindTex(gl, 11, image.tex);
      P.copy.use().set({ uSrc: 11 });
      this.fullscreen(T.disp.fb, T.disp.w, T.disp.h);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
      P.motes.use().set({ ...U, uViewProj: C.viewProj, uFwd: C.b.fwd, uHeight: T.disp.h, uDepth: 10, uSize: [T.disp.w, T.disp.h] });
      gl.drawArrays(gl.POINTS, 0, Q.motes);
      gl.disable(gl.BLEND);
      image = T.disp;
    }

    // 7. bloom
    let src = image;
    P.down.use().set({ uSrc: 11 });
    T.bloom.forEach((b, i) => {
      bindTex(gl, 11, src.tex);
      P.down.set({ uKaris: i === 0 ? 1 : 0 });
      this.fullscreen(b.fb, b.w, b.h);
      src = b;
    });
    P.up.use().set({ uSrc: 11 });
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    for (let i = T.bloom.length - 1; i > 0; i--) {
      bindTex(gl, 11, T.bloom[i].tex);
      this.fullscreen(T.bloom[i - 1].fb, T.bloom[i - 1].w, T.bloom[i - 1].h);
    }
    gl.disable(gl.BLEND);

    this.meterDt = (this.meterDt || 0) + dt;
    if (this.reset || cam.instantExposure || !this.adaptNow || this.frame % 4 === 0) {
      // 8. exposure
      bindTex(gl, 11, image.tex);
      P.lum.use().set({ uSrc: 11 });
      this.fullscreen(this.lumT.fb, 64, 64);
      bindTex(gl, 11, this.lumT.tex);
      gl.generateMipmap(gl.TEXTURE_2D);
      const a0 = this.adapt[(this.meterCount || 0) & 1], a1 = this.adapt[((this.meterCount || 0) & 1) ^ 1];
      bindTex(gl, 12, a0.tex);
      P.adapt.use().set({ uLum: 11, uPrev: 12, uDt: this.meterDt, uReset: this.reset || cam.instantExposure ? 1 : 0 });
      this.fullscreen(a1.fb, 1, 1);
      this.adaptNow = a1;
      this.meterDt = 0;
      this.meterCount = (this.meterCount || 0) + 1;
    }

    // 9. body camera
    bindTex(gl, 11, image.tex); bindTex(gl, 12, T.bloom[0].tex); bindTex(gl, 13, this.dirt); bindTex(gl, 14, this.adaptNow.tex);
    P.final.use().set({
      uHdr: 11, uBloom: 12, uDirt: 13, uAdapt: 14, uDepth: 10, uInvViewProj: C.invClean, uPrevViewProj: prevVP,
      uAspect: C.aspect, uBodycam: cam.bodycam ? 1 : 0, uFrame: this.frame, uHdrOut: out.hdr ? 1 : 0,
      uPeak: out.peak, uExposureBias: out.exposureBias, uSkew: cam.skew || 0, uShutter: cam.shutter || 0, uFade: cam.fade ?? 1,
      uOut: [this.outW, this.outH],
    });
    this.fullscreen(null, this.outW, this.outH);

    this.prevViewProj = C.viewProj;
    this.reset = false;
    this.frame++;
  }
}

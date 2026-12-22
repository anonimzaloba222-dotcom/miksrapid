// The survivor: loading, animation blending driven by the player controller, and the draw calls.
import { parseGlb } from './glb.js';
import { clamp } from './math.js';

const LOCO = ['walk', 'walk_back', 'strafe_l', 'strafe_r', 'jog', 'sprint', 'crouch_walk'];
const SPEEDS = { walk: 1.32, walk_back: 0.73, strafe_l: 1.43, strafe_r: 1.38, jog: 2.98, sprint: 4.45, crouch_walk: 0.93 };
const KINDS = [['skin', 1], ['hair', 2], ['cloth', 3], ['leather', 4], ['eye', 5]];
const FP_HIDE = new Set(['scarf']);   // hidden in first person along with the head_ meshes
const smooth = x => { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); };
const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));

// column-major affine helpers
function compose(o, t, q, s) {
  const [x, y, z, w] = q;
  o[0] = (1 - 2 * (y * y + z * z)) * s[0]; o[1] = 2 * (x * y + z * w) * s[0]; o[2] = 2 * (x * z - y * w) * s[0]; o[3] = 0;
  o[4] = 2 * (x * y - z * w) * s[1]; o[5] = (1 - 2 * (x * x + z * z)) * s[1]; o[6] = 2 * (y * z + x * w) * s[1]; o[7] = 0;
  o[8] = 2 * (x * z + y * w) * s[2]; o[9] = 2 * (y * z - x * w) * s[2]; o[10] = (1 - 2 * (x * x + y * y)) * s[2]; o[11] = 0;
  o[12] = t[0]; o[13] = t[1]; o[14] = t[2]; o[15] = 1;
  return o;
}
function mulInto(o, a, b) {
  for (let c = 0; c < 4; c++) {
    const x = b[c * 4], y = b[c * 4 + 1], z = b[c * 4 + 2], w = b[c * 4 + 3];
    for (let r = 0; r < 4; r++) o[c * 4 + r] = a[r] * x + a[4 + r] * y + a[8 + r] * z + a[12 + r] * w;
  }
  return o;
}
const qmul = (a, b) => [
  a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
  a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
  a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
  a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]];

// rotation of an affine matrix with (nearly) uniform scale
function quatOf(m) {
  const k = 1 / Math.hypot(m[0], m[1], m[2]);
  const a = m[0] * k, b = m[1] * k, c = m[2] * k, d = m[4] * k, e = m[5] * k, f = m[6] * k, g = m[8] * k, h = m[9] * k, i = m[10] * k;
  const t = a + e + i;
  if (t > 0) { const s = Math.sqrt(t + 1) * 2; return [(f - h) / s, (g - c) / s, (b - d) / s, s / 4]; }
  if (a > e && a > i) { const s = Math.sqrt(1 + a - e - i) * 2; return [s / 4, (d + b) / s, (g + c) / s, (f - h) / s]; }
  if (e > i) { const s = Math.sqrt(1 + e - a - i) * 2; return [(d + b) / s, s / 4, (h + f) / s, (g - c) / s]; }
  const s = Math.sqrt(1 + i - a - e) * 2;
  return [(g + c) / s, (h + f) / s, s / 4, (b - d) / s];
}

async function fetchGlb(url) {
  const r = await fetch(url);
  if (!r.ok) return null;
  return parseGlb(await r.arrayBuffer());
}

export async function loadCharacter(gl, base, maxTexture) {
  const model = await fetchGlb(base + 'character.glb');
  if (!model) return null;
  let anims = null, meta = { clips: {} };
  try {
    anims = await fetchGlb(base + 'anims.glb');
    const r = await fetch(base + 'anims.json');
    if (r.ok) meta = await r.json();
  } catch (e) { console.info('no animations:', e.message); }
  const c = new Character(gl);
  await c.build(model, anims, meta, maxTexture);
  return c;
}

class Character {
  constructor(gl) {
    this.gl = gl;
    this.pos = [0, 0, 0];
    this.yaw = 0;
    this.phase = 0;
    this.breath = 0;
    this.air = 0;
    this.land = 9;
    this.jumpT = 9;
    this.turning = 0;
    this.weights = {};
    this.times = {};
    this.blobs = new Float32Array(12);
    this.clips = {};
    this.stride = 0;
  }

  async build(model, anims, meta, maxTexture) {
    const gl = this.gl, J = model.json;
    this.nodes = model.nodes;
    this.order = model.order;
    const byName = new Map(this.nodes.map((n, i) => [n.name, i]));
    this.byName = byName;
    this.local = this.nodes.map(n => ({ t: [...n.t], r: [...n.r] }));
    this.world = this.nodes.map(() => new Float32Array(16));
    const skin = J.skins[0];
    this.joints = skin.joints;
    const ibm = model.accessor(skin.inverseBindMatrices);
    this.inverse = this.joints.map((_, i) => ibm.subarray(i * 16, i * 16 + 16));
    this.palette = new Float32Array(this.joints.length * 12);

    // one vertex and index buffer; one range per material (the head apart, so first person can drop it)
    const groups = new Map();
    let verts = 0, total = 0;
    for (const n of this.nodes) {
      if (n.mesh === undefined) continue;
      const head = n.name.startsWith('head_') || FP_HIDE.has(n.name);
      for (const p of J.meshes[n.mesh].primitives) {
        if (J.materials[p.material].name.startsWith('cornea')) continue;   // a clear shell over the eye
        const key = `${p.material}:${head}`;
        if (!groups.has(key)) groups.set(key, { material: p.material, head, prims: [] });
        const prim = { p, count: J.accessors[p.attributes.POSITION].count, indices: J.accessors[p.indices].count };
        groups.get(key).prims.push(prim);
        verts += prim.count; total += prim.indices;
      }
    }
    const pos = new Float32Array(verts * 3), nrm = new Float32Array(verts * 3), uv = new Float32Array(verts * 2);
    const jnt = new Uint16Array(verts * 4), wgt = new Float32Array(verts * 4), idx = new Uint32Array(total);
    let v = 0, at = 0;
    this.ranges = [];
    for (const g of groups.values()) {
      const first = at;
      for (const { p, count, indices } of g.prims) {
        const A = p.attributes;
        pos.set(model.accessor(A.POSITION), v * 3);
        nrm.set(model.accessor(A.NORMAL), v * 3);
        if (A.TEXCOORD_0 !== undefined) uv.set(model.accessor(A.TEXCOORD_0), v * 2);
        jnt.set(model.accessor(A.JOINTS_0), v * 4);
        wgt.set(model.accessor(A.WEIGHTS_0), v * 4);
        const ii = model.accessor(p.indices);
        for (let k = 0; k < indices; k++) idx[at + k] = ii[k] + v;
        v += count; at += indices;
      }
      this.ranges.push({ first, count: at - first, head: g.head, material: g.material });
    }
    this.indexCount = at;
    this.vao = gl.createVertexArray();
    gl.bindVertexArray(this.vao);
    [[pos, 3, gl.FLOAT], [nrm, 3, gl.FLOAT], [uv, 2, gl.FLOAT], [jnt, 4, gl.UNSIGNED_SHORT], [wgt, 4, gl.FLOAT]].forEach(([data, n, type], loc) => {
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(loc);
      if (type === gl.FLOAT) gl.vertexAttribPointer(loc, n, type, false, 0, 0);
      else gl.vertexAttribIPointer(loc, n, type, 0, 0);
    });
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
    gl.bindVertexArray(null);

    await this.loadMaterials(model, maxTexture);

    gl.activeTexture(gl.TEXTURE11);
    this.bones = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this.bones);
    gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA32F, 3, this.joints.length);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.bindTexture(gl.TEXTURE_2D, null);

    // clips, retargeted by node name; channels for unknown nodes are dropped
    for (const a of anims?.json.animations || []) {
      const info = meta.clips?.[a.name] || {};
      const tracks = [];
      let duration = 0;
      for (const ch of a.channels) {
        const node = byName.get(anims.nodes[ch.target.node].name), path = ch.target.path;
        if (node === undefined || (path !== 'rotation' && path !== 'translation')) continue;
        const s = a.samplers[ch.sampler];
        const t = anims.accessor(s.input), values = anims.accessor(s.output);
        duration = Math.max(duration, t[t.length - 1]);
        tracks.push({ node, rot: path === 'rotation', t, values, step: s.interpolation === 'STEP' });
      }
      // phase 0 is where the left foot lands, in every gait
      const l = info.footDown?.l || [];
      const plant = l.length > 1 && l[0][0] === 0 && l[l.length - 1][1] > duration - 0.05 ? l[l.length - 1][0] : l[0]?.[0] || 0;
      this.clips[a.name] = { tracks, duration: duration || 1, speed: Math.abs(info.speed || 0) || SPEEDS[a.name] || 0,
        loop: info.loop !== false, yawRate: info.yawRate, offset: plant / (duration || 1) };
      this.weights[a.name] = a.name === 'idle' ? 1 : 0;
      this.times[a.name] = 0;
    }
    this.pose({}, 1);
    this.upload();
  }

  async loadMaterials(model, maxTexture) {
    const gl = this.gl, J = model.json, cache = new Map();
    gl.activeTexture(gl.TEXTURE0);
    const white = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, white);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([255, 255, 255, 255]));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    const load = async (ref, srgb) => {
      if (!ref) return white;
      const source = J.textures[ref.index].source ?? J.textures[ref.index].extensions?.EXT_texture_webp?.source;
      const key = `${source}:${srgb}`;
      if (!cache.has(key)) cache.set(key, (async () => {
        const im = J.images[source], opts = { colorSpaceConversion: 'none', premultiplyAlpha: 'none' };
        let bmp = await createImageBitmap(new Blob([model.view(im.bufferView)], { type: im.mimeType }), opts);
        const k = maxTexture / Math.max(bmp.width, bmp.height);
        if (k < 1) {
          const small = await createImageBitmap(bmp, { ...opts, resizeWidth: Math.round(bmp.width * k), resizeHeight: Math.round(bmp.height * k), resizeQuality: 'high' });
          bmp.close(); bmp = small;
        }
        gl.activeTexture(gl.TEXTURE0);
        const t = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, t);
        gl.texImage2D(gl.TEXTURE_2D, 0, srgb ? gl.SRGB8_ALPHA8 : gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, bmp);
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        bmp.close();
        return t;
      })());
      return cache.get(key);
    };
    this.materials = [];
    for (const m of J.materials) {
      const p = m.pbrMetallicRoughness || {};
      this.materials.push({
        base: p.baseColorFactor || [1, 1, 1, 1], rough: p.roughnessFactor ?? 1, metal: p.metallicFactor ?? 1,
        kind: KINDS.find(k => m.name.startsWith(k[0]))?.[1] || 0,
        albedo: await load(p.baseColorTexture, true), normal: await load(m.normalTexture, false),
        orm: await load(p.metallicRoughnessTexture, false), hasNormal: m.normalTexture ? 1 : 0,
      });
    }
    gl.bindTexture(gl.TEXTURE_2D, null);
  }

  sample(track, time, out) {
    const t = track.t, n = track.rot ? 4 : 3, v = track.values;
    let lo = 0, hi = t.length - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (t[m] <= time) lo = m; else hi = m; }
    const k = track.step || hi === lo ? 0 : clamp((time - t[lo]) / (t[hi] - t[lo]), 0, 1);
    let sign = 1;
    if (track.rot && v[lo * 4] * v[hi * 4] + v[lo * 4 + 1] * v[hi * 4 + 1] + v[lo * 4 + 2] * v[hi * 4 + 2] + v[lo * 4 + 3] * v[hi * 4 + 3] < 0) sign = -1;
    for (let i = 0; i < n; i++) out[i] = v[lo * n + i] * (1 - k) + v[hi * n + i] * k * sign;
    return out;
  }

  // blend the weighted clips, add the procedural bends and write the skinning matrices
  pose(extra, total) {
    const n = this.nodes.length;
    const acc = this.acc ||= new Float64Array(n * 7), wr = this.wr ||= new Float64Array(n), wt = this.wt ||= new Float64Array(n);
    acc.fill(0); wr.fill(0); wt.fill(0);
    const tmp = [0, 0, 0, 0];
    for (const name in this.clips) {
      const w = total ? this.weights[name] / total : 0;
      if (w < 0.002) continue;
      for (const tr of this.clips[name].tracks) {
        this.sample(tr, this.times[name], tmp);
        const o = tr.node * 7;
        if (tr.rot) {
          const s = acc[o] * tmp[0] + acc[o + 1] * tmp[1] + acc[o + 2] * tmp[2] + acc[o + 3] * tmp[3] < 0 ? -w : w;
          for (let i = 0; i < 4; i++) acc[o + i] += tmp[i] * s;
          wr[tr.node] += w;
        } else {
          for (let i = 0; i < 3; i++) acc[o + 4 + i] += tmp[i] * w;
          wt[tr.node] += w;
        }
      }
    }
    for (let i = 0; i < n; i++) {
      const L = this.local[i], rest = this.nodes[i], o = i * 7;
      if (wr[i] > 0.001) {
        const l = Math.hypot(acc[o], acc[o + 1], acc[o + 2], acc[o + 3]) || 1;
        for (let k = 0; k < 4; k++) L.r[k] = acc[o + k] / l;
      } else L.r = [...rest.r];
      for (let k = 0; k < 3; k++) L.t[k] = wt[i] > 0.001 ? acc[o + 4 + k] / wt[i] : rest.t[k];
    }
    const m = this.scratch ||= new Float32Array(16);
    for (const i of this.order) {
      const node = this.nodes[i], L = this.local[i];
      const parent = node.parent < 0 ? null : this.world[node.parent];
      let r = L.r;
      const bend = extra[node.name];
      if (bend && parent) {
        // bend is [pitch, yaw] in the character's own frame: turn it into the parent's frame
        const d = qmul([0, Math.sin(bend[1] / 2), 0, Math.cos(bend[1] / 2)], [Math.sin(bend[0] / 2), 0, 0, Math.cos(bend[0] / 2)]);
        const p = quatOf(parent);
        r = qmul(qmul([-p[0], -p[1], -p[2], p[3]], qmul(d, p)), r);
      }
      compose(parent ? m : this.world[i], L.t, r, node.s);
      if (parent) mulInto(this.world[i], parent, m);
    }
    for (let j = 0; j < this.joints.length; j++) {
      mulInto(m, this.world[this.joints[j]], this.inverse[j]);
      const P = this.palette, o = j * 12;
      for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) P[o + r * 4 + c] = m[c * 4 + r];
    }
  }

  // state from the player: position, look direction, velocity
  update(dt, player, firstPerson) {
    const speed = Math.hypot(player.vel[0], player.vel[2]);
    const sy = Math.sin(player.yaw), cy = Math.cos(player.yaw);
    const fwd = -player.vel[0] * sy - player.vel[2] * cy, left = -(player.vel[0] * cy - player.vel[2] * sy);

    // facing: follow the view while moving; standing, only turn once the view has swung well round
    const diff = wrap(player.yaw - this.yaw);
    let turnRate = 0;
    if (firstPerson) { this.yaw = player.yaw; turnRate = Math.abs(player.yawRate) > 0.9 ? player.yawRate : 0; this.turning = 0; }
    else if (speed > 0.25 || !player.grounded) { this.yaw += diff * Math.min(1, dt * 10); this.turning = 0; }
    else {
      if (Math.abs(diff) > 1.0) this.turning = Math.sign(diff);
      if (this.turning) {
        turnRate = this.turning * clamp(Math.abs(diff) * 3, 1.0, 2.6);
        this.yaw += Math.sign(diff) * Math.min(Math.abs(diff), Math.abs(turnRate) * dt);
        if (Math.abs(diff) < 0.06) this.turning = 0;
      }
    }

    // jumping and falling
    if (player.jumped) { player.jumped = false; this.jumpT = 0; this.air = 0.2; this.times.jump_start = 0.28; }
    if (!player.grounded) { this.air += dt; this.land = 9; }
    else { if (this.air > 0.25) { this.land = 0; this.times.jump_land = 0.05; } this.air = 0; this.jumpT = 9; }
    this.jumpT += dt; this.land += dt;

    const crouch = player.height < 1.45;
    const target = {};
    const add = (name, v) => {
      const k = this.clips[name] ? name : 'idle';
      if (v > 0.001 && this.clips[k]) target[k] = (target[k] || 0) + v;
    };
    if (this.air > 0.08) add(this.jumpT < 0.28 ? 'jump_start' : 'jump_air', 1);
    else {
      const moving = smooth(speed / 0.45);
      const landing = clamp(this.land < 1.0 ? (1 - this.land) * 2 : 0, 0, 1) * (1 - moving * 0.75);
      add('jump_land', landing);
      const rest = 1 - landing;
      if (moving < 1) add(turnRate ? (turnRate > 0 ? 'turn_l' : 'turn_r') : crouch ? 'crouch_idle' : 'idle', (1 - moving) * rest);
      if (moving > 0) {
        if (crouch) add('crouch_walk', moving * rest);
        else {
          const f = Math.max(fwd, 0), b = Math.max(-fwd, 0), s = Math.abs(left), sum = f + b + s || 1;
          const run = clamp((speed - SPEEDS.walk * 1.15) / (SPEEDS.jog - SPEEDS.walk * 1.15), 0, 1);
          const fast = clamp((speed - SPEEDS.jog * 1.03) / (SPEEDS.sprint - SPEEDS.jog * 1.03), 0, 1);
          const k = moving * rest / sum;
          add('walk', k * f * (1 - run));
          add('jog', k * f * run * (1 - fast));
          add('sprint', k * f * run * fast);
          add('walk_back', k * b);
          add(left > 0 ? 'strafe_l' : 'strafe_r', k * s);
        }
      }
    }
    let total = 0;
    const rate = this.air > 0.08 ? 14 : 9;
    for (const name in this.weights) {
      this.weights[name] += ((target[name] || 0) - this.weights[name]) * Math.min(1, dt * rate);
      if (this.weights[name] < 0.002 && !target[name]) this.weights[name] = 0;
      total += this.weights[name];
    }
    // one gait phase shared by all gaits, advanced so that the planted foot keeps up with the ground
    let cycle = 0, lw = 0;
    for (const name of LOCO) {
      const w = this.weights[name];
      if (w) { cycle += w * this.clips[name].speed * this.clips[name].duration; lw += w; }
    }
    this.stride = lw > 0.01 ? cycle / lw / 2 : 0;
    if (lw > 0.001) this.phase = (this.phase + dt * speed / (cycle / lw)) % 1;
    for (const name in this.weights) {
      const c = this.clips[name];
      if (LOCO.includes(name)) this.times[name] = ((this.phase + c.offset) % 1) * c.duration;
      else if (name.startsWith('turn_')) this.times[name] = (this.times[name] + dt * clamp(Math.abs(turnRate / (c.yawRate || 1)), 0.6, 2.2)) % c.duration;
      else if (c.loop) this.times[name] = (this.times[name] + dt) % c.duration;
      else this.times[name] = Math.min(this.times[name] + dt, c.duration);
    }

    // first person keeps the body a little behind the camera so the chest does not fill the view
    const back = firstPerson ? 0.13 : 0;
    this.pos = [player.pos[0] + Math.sin(this.yaw) * back, player.grounded ? player.smoothY : player.pos[1], player.pos[2] + Math.cos(this.yaw) * back];

    // breathing, and the head following the view
    this.breath += dt * (1.5 + player.exertion * 3);
    const br = Math.sin(this.breath) * (0.008 + 0.022 * player.exertion);
    const look = clamp(wrap(player.yaw - this.yaw), -0.9, 0.9), pitch = firstPerson ? 0 : clamp(player.pitch, -0.6, 0.6);
    this.pose({ spine_02: [-br, look * 0.25], spine_03: [br * 0.5 - pitch * 0.15, look * 0.2],
      neck_01: [-pitch * 0.25, look * 0.2], head: [-pitch * 0.3, look * 0.2] }, total);
    this.upload();
    this.contacts();
  }

  upload() {
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE11);
    gl.bindTexture(gl.TEXTURE_2D, this.bones);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 3, this.joints.length, gl.RGBA, gl.FLOAT, this.palette);
  }

  model() {
    const s = Math.sin(this.yaw + Math.PI), c = Math.cos(this.yaw + Math.PI);
    return new Float32Array([c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, this.pos[0], this.pos[1], this.pos[2], 1]);
  }

  worldPos(name) {
    const i = this.byName.get(name);
    if (i === undefined) return this.pos;
    const w = this.world[i], m = this.model();
    return [0, 1, 2].map(r => m[r] * w[12] + m[4 + r] * w[13] + m[8 + r] * w[14] + m[12 + r]);
  }

  contacts() {
    ['ball_l', 'ball_r'].forEach((name, i) => {
      const p = this.worldPos(name), lift = clamp((p[1] - this.pos[1] - 0.03) / 0.2, 0, 1);
      this.blobs.set([p[0], this.pos[1], p[2], 0.6 * (1 - lift)], i * 4);
    });
    const hip = this.worldPos('pelvis');
    this.blobs.set([hip[0], this.pos[1], hip[2], this.air > 0.08 ? 0.15 : 0.42], 8);
  }

  drawDepth(prog, viewProj) {
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE11);
    gl.bindTexture(gl.TEXTURE_2D, this.bones);
    gl.bindSampler(11, null);
    prog.use().set({ uViewProj: viewProj, uModel: this.model(), uBones: 11 });
    gl.bindVertexArray(this.vao);
    gl.drawElements(gl.TRIANGLES, this.indexCount, gl.UNSIGNED_INT, 0);
  }

  draw(prog, firstPerson) {
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE11);
    gl.bindTexture(gl.TEXTURE_2D, this.bones);
    gl.bindSampler(11, null);
    prog.set({ uModel: this.model(), uBones: 11, uAlbedo: 0, uNormalMap: 1, uOrm: 2 });
    for (const u of [0, 1, 2]) gl.bindSampler(u, null);
    gl.bindVertexArray(this.vao);
    for (const r of this.ranges) {
      if (firstPerson && r.head) continue;
      const m = this.materials[r.material];
      [m.albedo, m.normal, m.orm].forEach((t, u) => { gl.activeTexture(gl.TEXTURE0 + u); gl.bindTexture(gl.TEXTURE_2D, t); });
      prog.set({ uBase: m.base, uRough: m.rough, uMetal: m.metal, uKind: m.kind, uHasNormal: m.hasNormal });
      gl.drawElements(gl.TRIANGLES, r.count, gl.UNSIGNED_INT, r.first * 4);
    }
  }
}

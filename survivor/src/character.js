// Loading, animation state machine and procedural layers (IK, look-at, face, springs).
import * as THREE from 'three';
import { upgradeCharacter, shared } from './materials.js';
import { Springs } from './springs.js';
import { clamp, damp, lerp, smooth, noise1, rotateWorld, setWorldQuaternion, solveTwoBone } from './util.js';

const LOCO = ['walk', 'walk_back', 'strafe_l', 'strafe_r', 'jog', 'sprint', 'crouch_walk'];
const SPEEDS = { walk: 1.4, walk_back: 1.1, strafe_l: 1.2, strafe_r: 1.2, jog: 3.0, sprint: 5.2, crouch_walk: 0.9 };
const UP = new THREE.Vector3(0, 1, 0);

export class Character {
  constructor() {
    this.root = new THREE.Group();
    this.bones = {};
    this.clips = {};
    this.info = {};
    this.weights = {};
    this.phase = 0;
    this.time = 0;
    this.breathPhase = 0;
    this.exertion = 0;
    this.oneShot = null;      // { name, t, duration }
    this.morphs = [];
    this.headMeshes = [];
    this.lookTarget = null;
    this.look = new THREE.Vector2();
    this.blink = { next: 1.7, t: 1 };
    this.saccade = new THREE.Vector2();
    this.lean = new THREE.Vector2();
    this.pelvisOffset = 0;
    this.feet = { l: {}, r: {} };
    this.handIK = null;       // { target: Vector3, weight }
    this.saved = [];
  }

  async load(loader, base, renderer, warn) {
    const gltf = await loader.loadAsync(base + 'character.glb').catch((e) => { warn('character.glb missing', e); return null; });
    if (gltf) {
      this.model = gltf.scene;
      this.materials = upgradeCharacter(this.model, renderer.capabilities.getMaxAnisotropy());
    } else {
      this.model = new THREE.Mesh(new THREE.CapsuleGeometry(0.25, 1.3, 8, 16).translate(0, 0.9, 0), new THREE.MeshStandardMaterial({ color: 0x6b6256 }));
      this.materials = [this.model.material];
    }
    this.root.add(this.model);
    this.model.updateMatrixWorld(true);
    this.model.traverse((o) => {
      if (o.isBone) { this.bones[o.name] = o; return; }
      if (!o.isMesh) return;
      if (o.morphTargetDictionary) this.morphs.push(o);
      let p = o, head = false;
      while (p && p !== this.model) { if (p.name.startsWith('head_')) head = true; p = p.parent; }
      if (head) this.headMeshes.push(o);
    });
    this.boneList = Object.values(this.bones);
    this.saved = this.boneList.map((b) => ({ p: b.position.clone(), q: b.quaternion.clone() }));
    this.rest = this.saved.map((s) => ({ p: s.p.clone(), q: s.q.clone() }));
    // rest orientations in model space, for eye aiming and flat feet
    this.restWorld = new Map(this.boneList.map((b) => [b, b.getWorldQuaternion(new THREE.Quaternion())]));
    this.ankle = this.bones.foot_l ? this.bones.foot_l.getWorldPosition(new THREE.Vector3()).y : 0.08;
    this.springs = new Springs(this.boneList);

    let meta = { clips: {} };
    try { meta = await (await fetch(base + 'anims.json')).json(); } catch (e) { warn('anims.json missing', e); }
    const anims = await loader.loadAsync(base + 'anims.glb').catch((e) => { warn('anims.glb missing', e); return { animations: [] }; });
    this.mixer = new THREE.AnimationMixer(this.model);
    for (const clip of anims.animations) {
      // drop tracks whose node does not exist in this character
      clip.tracks = clip.tracks.filter((t) => this.model.getObjectByName(THREE.PropertyBinding.parseTrackName(t.name).nodeName));
      const action = this.mixer.clipAction(clip);
      const info = meta.clips?.[clip.name] || {};
      this.clips[clip.name] = action;
      this.info[clip.name] = {
        duration: clip.duration || 1,
        loop: info.loop ?? !/jump_start|jump_land|pickup|open_door|turn_|inspect/.test(clip.name),
        speed: Math.abs(info.speed || 0) || SPEEDS[clip.name] || 0,
        footDown: info.footDown,
        event: info.event ?? (clip.duration * 0.5),
        // phase offset so every locomotion clip plants the left foot at phase 0
        offset: (info.footDown?.l?.[0]?.[0] || 0) / (clip.duration || 1),
      };
      action.play();
      action.setEffectiveWeight(0);
      action.paused = true;
      this.weights[clip.name] = 0;
    }
  }

  play(name) {
    if (!this.clips[name]) return 0;
    this.oneShot = { name, t: 0, duration: this.info[name].duration };
    return this.oneShot.duration;
  }

  /** Target clip weights from the movement state. */
  targets(s) {
    const w = {};
    const add = (n, v) => { if (v > 0.001) w[this.clips[n] ? n : 'idle'] = (w[this.clips[n] ? n : 'idle'] || 0) + v; };
    if (this.oneShot) { add(this.oneShot.name, 1); return w; }
    if (s.airborne) { add('jump_air', 1); return w; }
    const speed = Math.hypot(s.localVel.x, s.localVel.y);
    const moving = smooth(speed / 0.5);
    if (moving < 1) {
      const still = s.turning ? (s.turning > 0 ? 'turn_l' : 'turn_r') : s.crouch ? 'crouch_idle' : s.alert ? 'idle_alert' : 'idle';
      add(still, 1 - moving);
    }
    if (moving > 0) {
      if (s.crouch) add('crouch_walk', moving);
      else {
        const x = s.localVel.x, z = s.localVel.y; // +x = character's left, +z = forward
        const fwd = Math.max(z, 0), back = Math.max(-z, 0), side = Math.abs(x), sum = fwd + back + side || 1;
        const run = clamp((speed - this.speedOf('walk')) / (this.speedOf('jog') - this.speedOf('walk')), 0, 1);
        const fast = clamp((speed - this.speedOf('jog')) / (this.speedOf('sprint') - this.speedOf('jog')), 0, 1);
        const f = moving * fwd / sum;
        add('walk', f * (1 - run));
        add('jog', f * run * (1 - fast));
        add('sprint', f * run * fast);
        add('walk_back', moving * back / sum);
        add(x > 0 ? 'strafe_l' : 'strafe_r', moving * side / sum);
      }
    }
    return w;
  }

  speedOf(name) { return this.info[name]?.speed || SPEEDS[name] || 1; }

  update(dt, s, env) {
    this.time += dt;
    // restore the mixer's own pose before it runs (it only writes values that changed)
    this.boneList.forEach((b, i) => { b.position.copy(this.saved[i].p); b.quaternion.copy(this.saved[i].q); });

    const speed = Math.hypot(s.localVel.x, s.localVel.y);
    const target = this.targets(s);
    const rate = this.oneShot || s.airborne ? 14 : 8;
    let total = 0;
    for (const n in this.weights) {
      this.weights[n] += ((target[n] || 0) - this.weights[n]) * damp(rate, dt);
      if (this.weights[n] < 0.001 && !target[n]) this.weights[n] = 0;
      total += this.weights[n];
    }
    // shared gait phase: advance so that ground speed matches the blended stride
    let stride = 0, lw = 0;
    for (const n of LOCO) {
      const w = this.weights[n] || 0;
      if (w) { stride += w * this.speedOf(n) * this.info[n].duration; lw += w; }
    }
    if (lw > 0.001) this.phase = (this.phase + dt * speed / (stride / lw)) % 1;

    for (const n in this.weights) {
      const a = this.clips[n], info = this.info[n];
      a.setEffectiveWeight(total ? this.weights[n] / total : 0);
      if (LOCO.includes(n)) a.time = ((this.phase + info.offset) % 1) * info.duration;
      else if (this.oneShot?.name === n) a.time = Math.min(this.oneShot.t, info.duration - 1e-3);
      else if (info.loop) a.time = (a.time + dt) % info.duration;
      else if (n.startsWith('turn_')) a.time = this.weights[n] > 0.05 ? (a.time + dt) % info.duration : 0;
    }
    if (this.oneShot) {
      this.oneShot.t += dt;
      if (this.oneShot.t >= this.oneShot.duration) this.oneShot = null;
    }
    this.mixer?.update(0);
    this.boneList.forEach((b, i) => { this.saved[i].p.copy(b.position); this.saved[i].q.copy(b.quaternion); });
    this.procedural(dt, s, env);
  }

  /** Force one clip at time t (QA hooks). */
  pose(name, t) {
    this.boneList.forEach((b, i) => { b.position.copy(this.saved[i].p); b.quaternion.copy(this.saved[i].q); });
    for (const n in this.clips) {
      const a = this.clips[n], d = this.info[n].duration;
      this.weights[n] = n === name ? 1 : 0;
      a.setEffectiveWeight(this.weights[n]);
      if (n === name) a.time = this.info[n].loop ? ((t % d) + d) % d : clamp(t, 0, d - 1e-3);
    }
    this.mixer?.update(0);
    this.boneList.forEach((b, i) => { this.saved[i].p.copy(b.position); this.saved[i].q.copy(b.quaternion); });
  }

  procedural(dt, s, env) {
    const B = this.bones;
    this.root.updateMatrixWorld(true);
    const yawQ = new THREE.Quaternion().setFromAxisAngle(UP, this.root.rotation.y);
    const right = new THREE.Vector3(-1, 0, 0).applyQuaternion(yawQ); // character faces +Z
    const fwd = new THREE.Vector3(0, 0, 1).applyQuaternion(yawQ);
    const q = new THREE.Quaternion();

    // exertion, breathing
    const effort = clamp(Math.hypot(s.localVel.x, s.localVel.y) / 5.2, 0, 1);
    this.exertion += (effort - this.exertion) * damp(effort > this.exertion ? 0.35 : 0.12, dt);
    this.breathPhase += dt * lerp(1.5, 4.6, this.exertion);
    const breath = Math.sin(this.breathPhase) * 0.5 + 0.5;
    shared.sweat.value = 0.35 + this.exertion * 0.6;
    if (B.spine_02) rotateWorld(B.spine_02, q.setFromAxisAngle(right, breath * lerp(0.008, 0.03, this.exertion)));
    for (const n of ['clavicle_l', 'clavicle_r']) if (B[n]) rotateWorld(B[n], q.setFromAxisAngle(fwd, (n.endsWith('l') ? 1 : -1) * breath * 0.012 * (1 + this.exertion * 2)));

    // lean into acceleration and turns
    const want = new THREE.Vector2(clamp(s.accel.y * 0.012 + Math.max(s.localVel.y - 2, 0) * 0.018, -0.1, 0.16), clamp(s.turnRate * s.localVel.y * 0.022 - s.accel.x * 0.01, -0.14, 0.14));
    this.lean.lerp(want, damp(6, dt));
    if (B.spine_01) {
      rotateWorld(B.spine_01, q.setFromAxisAngle(right, -this.lean.x));
      rotateWorld(B.spine_01, q.setFromAxisAngle(fwd, this.lean.y));
    }

    // the controller owns the heading: cancel any pelvis yaw baked into the turn clips
    const turn = Math.min(1, (this.weights.turn_l || 0) + (this.weights.turn_r || 0));
    if (turn > 0 && B.pelvis) {
      const rel = B.pelvis.getWorldQuaternion(new THREE.Quaternion())
        .multiply(this.restWorld.get(B.pelvis).clone().invert()).premultiply(yawQ.clone().invert());
      const f = new THREE.Vector3(0, 0, 1).applyQuaternion(rel);
      rotateWorld(B.pelvis, q.setFromAxisAngle(UP, -Math.atan2(f.x, f.z) * turn));
    }
    this.footIK(dt, s, env, fwd);
    this.lookAt(dt, right, yawQ);

    if (this.handIK && this.handIK.weight > 0 && B.hand_r) {
      solveTwoBone(B.upperarm_r, B.lowerarm_r, B.hand_r, this.handIK.target, this.handIK.weight,
        right.clone().multiplyScalar(0.5).addScaledVector(fwd, -1));
    }
    this.face(dt, breath);
    this.springs.update(dt);
  }

  planted(side) {
    let w = 0, total = 0;
    for (const n in this.weights) {
      const wt = this.weights[n];
      if (!wt) continue;
      total += wt;
      const fd = this.info[n].footDown?.[side];
      if (!fd) { if (!LOCO.includes(n)) w += wt; continue; }
      const t = this.clips[n].time;
      if (fd.some(([a, b]) => (a <= b ? t >= a && t <= b : t >= a || t <= b))) w += wt;
    }
    return total ? w / total > 0.6 : true;
  }

  footIK(dt, s, env, fwd) {
    const B = this.bones;
    if (!B.foot_l || !B.foot_r || !env) return;
    const base = this.root.position.y;
    const data = [];
    let lowest = 0;
    for (const side of ['l', 'r']) {
      const foot = B['foot_' + side], state = this.feet[side];
      const anim = foot.getWorldPosition(new THREE.Vector3());
      const target = anim.clone();
      const lift = anim.y - base - this.ankle; // height of the animated foot above flat ground
      // lock planted feet in world space so blends and turns do not slide them
      const plant = !s.airborne && this.planted(side) && lift < 0.08;
      if (plant && !state.lock) state.lock = anim.clone();
      state.w = clamp((state.w || 0) + (plant ? dt * 14 : -dt * 9), 0, 1);
      if (state.lock) {
        if (Math.hypot(state.lock.x - anim.x, state.lock.z - anim.z) > 0.16) state.lock.lerp(anim, damp(12, dt));
        if (Math.hypot(state.lock.x - anim.x, state.lock.z - anim.z) > 0.45) state.lock.copy(anim);
        target.x = lerp(anim.x, state.lock.x, state.w);
        target.z = lerp(anim.z, state.lock.z, state.w);
        if (!plant && state.w === 0) state.lock = null;
      }
      // ground under heel and toe
      const toe = B['ball_' + side]?.getWorldPosition(new THREE.Vector3()) || anim;
      const g = Math.max(env.groundAt(target.x, target.z, base), env.groundAt(toe.x, toe.z, base));
      const off = s.airborne ? 0 : clamp(g - base, -0.4, 0.45);
      state.off = lerp(state.off ?? off, off, damp(off > (state.off ?? off) ? 25 : 14, dt));
      target.y += state.off;
      lowest = Math.min(lowest, state.off);
      data.push({ side, foot, target, q: foot.getWorldQuaternion(new THREE.Quaternion()) });
    }
    this.pelvisOffset = lerp(this.pelvisOffset, lowest, damp(10, dt));
    if (B.pelvis && Math.abs(this.pelvisOffset) > 1e-4) {
      const p = B.pelvis.getWorldPosition(new THREE.Vector3());
      p.y += this.pelvisOffset;
      B.pelvis.position.copy(B.pelvis.parent.worldToLocal(p));
      B.pelvis.updateWorldMatrix(false, true);
    }
    for (const d of data) {
      solveTwoBone(B['thigh_' + d.side], B['calf_' + d.side], d.foot, d.target, 1, fwd);
      setWorldQuaternion(d.foot, d.q);
    }
  }

  lookAt(dt, right, yawQ) {
    const B = this.bones;
    if (!B.head) return;
    const head = B.head.getWorldPosition(new THREE.Vector3());
    let yaw = 0, pitch = 0;
    if (this.lookTarget) {
      const d = this.lookTarget.clone().sub(head).applyQuaternion(yawQ.clone().invert());
      yaw = Math.atan2(d.x, d.z);
      pitch = Math.atan2(d.y, Math.hypot(d.x, d.z));
      if (Math.abs(yaw) > 2.2) { yaw = 0; pitch = 0; } // behind: face forward
    }
    yaw = clamp(yaw, -1.1, 1.1); pitch = clamp(pitch, -0.6, 0.5);
    this.look.x += (yaw - this.look.x) * damp(5, dt);
    this.look.y += (pitch - this.look.y) * damp(5, dt);
    const idleNoise = noise1(this.time * 0.35, 3) * 0.05;
    const q = new THREE.Quaternion();
    for (const [bone, share] of [[B.neck_01, 0.3], [B.head, 0.45]]) {
      if (!bone) continue;
      rotateWorld(bone, q.setFromAxisAngle(UP, this.look.x * share + idleNoise * share));
      rotateWorld(bone, q.setFromAxisAngle(right, this.look.y * share));
    }
    // eyes take the rest, with small saccades
    if (Math.floor(this.time * 1.7) !== this.saccadeStep) {
      this.saccadeStep = Math.floor(this.time * 1.7);
      this.saccade.set(noise1(this.saccadeStep * 7.3, 11) * 0.09, noise1(this.saccadeStep * 3.1, 23) * 0.05);
    }
    const ex = clamp(yaw - this.look.x * 0.75, -0.45, 0.45) + this.saccade.x;
    const ey = clamp(pitch - this.look.y * 0.75, -0.3, 0.3) + this.saccade.y;
    for (const n of ['eye_l', 'eye_r']) {
      const eye = B[n];
      if (!eye) continue;
      eye.quaternion.copy(this.rest[this.boneList.indexOf(eye)].q);
      eye.updateWorldMatrix(false, true);
      rotateWorld(eye, q.setFromAxisAngle(UP, ex));
      rotateWorld(eye, q.setFromAxisAngle(right, ey));
    }
  }

  morph(name, v) {
    for (const m of this.morphs) {
      const i = m.morphTargetDictionary[name];
      if (i !== undefined) m.morphTargetInfluences[i] = v;
    }
  }

  face(dt, breath) {
    const b = this.blink;
    b.next -= dt;
    if (b.next <= 0) { b.t = 0; b.next = 2.2 + Math.abs(noise1(this.time * 3.3, 5)) * 4; }
    b.t += dt / 0.16;
    const blink = b.t < 1 ? Math.sin(Math.PI * b.t) : 0;
    this.morph('blink_l', blink);
    this.morph('blink_r', blink);
    this.morph('breathe', breath * lerp(0.35, 1, this.exertion));
    this.morph('mouth_open', clamp(this.exertion * 1.2 - 0.25, 0, 1) * (0.15 + 0.25 * breath));
    this.morph('squint', 0.18 + noise1(this.time * 0.2, 9) * 0.08 + this.exertion * 0.15);
    this.morph('brow_down', 0.12 + this.exertion * 0.25);
  }

  setFirstPerson(on) {
    for (const m of this.headMeshes) for (const mat of [].concat(m.material)) { mat.colorWrite = !on; mat.depthWrite = !on && mat.blending !== THREE.AdditiveBlending; }
  }
}

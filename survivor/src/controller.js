// Input (keyboard, mouse, touch), movement physics and interactions.
import * as THREE from 'three';
import { clamp, damp, lerp, wrapAngle, smooth } from './util.js';

export class Input {
  constructor(canvas) {
    this.keys = new Set();
    this.pressed = new Set();
    this.stick = new THREE.Vector2();
    this.yaw = 0;
    this.pitch = -0.08;
    this.zoom = 1;
    addEventListener('keydown', (e) => {
      if (e.code === 'Space' || e.code.startsWith('Arrow')) e.preventDefault();
      if (!e.repeat) this.pressed.add(e.code);
      this.keys.add(e.code);
    });
    addEventListener('keyup', (e) => this.keys.delete(e.code));
    addEventListener('blur', () => this.keys.clear());
    let drag = null;
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse') canvas.requestPointerLock?.()?.catch?.(() => {});
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
    });
    addEventListener('pointerup', (e) => { if (drag?.id === e.pointerId) drag = null; });
    addEventListener('pointercancel', () => { drag = null; });
    addEventListener('pointermove', (e) => {
      if (document.pointerLockElement === canvas) this.turn(e.movementX, e.movementY, 0.0022);
      else if (drag?.id === e.pointerId) { this.turn(e.clientX - drag.x, e.clientY - drag.y, 0.005); drag.x = e.clientX; drag.y = e.clientY; }
    });
    addEventListener('wheel', (e) => { this.zoom = clamp(this.zoom * Math.exp(e.deltaY * 0.001), 0.3, 2.5); }, { passive: true });
    this.setupTouch();
  }

  turn(dx, dy, k) {
    this.yaw = wrapAngle(this.yaw - dx * k);
    this.pitch = clamp(this.pitch - dy * k, -1.1, 0.9);
  }

  setupTouch() {
    if (!matchMedia('(pointer: coarse)').matches) return;
    document.body.classList.add('touch');
    const stick = document.getElementById('stick'), nub = document.getElementById('nub');
    const move = (e) => {
      const r = stick.getBoundingClientRect();
      this.stick.set((e.clientX - r.x - r.width / 2) / 50, (e.clientY - r.y - r.height / 2) / 50);
      if (this.stick.length() > 1) this.stick.normalize();
      nub.style.transform = `translate(${this.stick.x * 36}px,${this.stick.y * 36}px)`;
    };
    const end = () => { this.stick.set(0, 0); nub.style.transform = ''; };
    stick.addEventListener('pointerdown', (e) => { stick.setPointerCapture(e.pointerId); move(e); });
    stick.addEventListener('pointermove', (e) => { if (stick.hasPointerCapture(e.pointerId)) move(e); });
    stick.addEventListener('pointerup', end);
    stick.addEventListener('pointercancel', end);
    for (const b of document.querySelectorAll('.btn')) {
      const k = b.dataset.k;
      b.addEventListener('pointerdown', (e) => { e.preventDefault(); this.keys.add(k); this.pressed.add(k); });
      for (const ev of ['pointerup', 'pointercancel', 'pointerleave']) b.addEventListener(ev, () => this.keys.delete(k));
    }
  }

  down(...codes) { return codes.some((c) => this.keys.has(c)); }
}

export class Controller {
  constructor(character, env, input) {
    this.c = character;
    this.env = env;
    this.input = input;
    this.pos = character.root.position;
    this.vel = new THREE.Vector3();
    this.yaw = 0;
    this.crouch = false;
    this.jog = false;
    this.airborne = false;
    this.jumpDelay = 0;
    this.landing = 0;
    this.action = null;
    this.nearest = null;
    this.state = { localVel: new THREE.Vector2(), accel: new THREE.Vector2(), turnRate: 0, turning: 0, airborne: false, crouch: false, alert: false };
    this.respawn();
  }

  respawn() {
    const s = this.env.spawn;
    this.pos.copy(s.pos);
    this.pos.y = this.env.groundAt(s.pos.x, s.pos.z, s.pos.y + 0.3);
    this.yaw = s.yaw;
    this.input.yaw = s.yaw;
    this.vel.set(0, 0, 0);
    this.c.root.rotation.y = s.yaw;
    this.airborne = false;
    this.action = null;
  }

  findInteractable() {
    let best = null, bd = 1.7;
    for (const i of this.env.interactables) {
      if (i.done) continue;
      const dx = i.pos.x - this.pos.x, dz = i.pos.z - this.pos.z, d = Math.hypot(dx, dz);
      const facing = d < 0.5 || (dx * Math.sin(this.yaw) + dz * Math.cos(this.yaw)) / d > 0.1;
      if (d < bd && facing) { best = i; bd = d; }
    }
    return best;
  }

  interact(item) {
    const clip = item.type === 'door' ? 'open_door' : 'pickup';
    const info = this.c.info[clip] || { duration: 1.6, event: 0.8 };
    const dx = item.pos.x - this.pos.x, dz = item.pos.z - this.pos.z, d = Math.hypot(dx, dz) || 1;
    const reach = item.type === 'door' ? 0.55 : 0.42;
    const stand = new THREE.Vector3(item.pos.x - dx / d * reach, this.pos.y, item.pos.z - dz / d * reach);
    this.action = {
      item, clip, t: 0, align: 0.35, duration: info.duration, event: info.event, applied: false,
      from: this.pos.clone(), stand, yaw0: this.yaw, yaw1: Math.atan2(dx, dz),
    };
    this.vel.set(0, 0, 0);
  }

  updateAction(dt) {
    const a = this.action, c = this.c;
    a.t += dt;
    const k = smooth(a.t / a.align);
    this.pos.x = lerp(a.from.x, a.stand.x, k);
    this.pos.z = lerp(a.from.z, a.stand.z, k);
    this.yaw = a.yaw0 + wrapAngle(a.yaw1 - a.yaw0) * k;
    if (a.t >= a.align && !a.started) { a.started = true; c.play(a.clip); }
    const t = a.t - a.align;
    const w = t < 0 ? 0 : t < a.event ? smooth((t - (a.event - 0.5)) / 0.5) : 1 - smooth((t - a.event - 0.15) / 0.45);
    c.handIK = { target: a.item.pos, weight: w };
    c.lookTarget = a.item.pos;
    if (t >= a.event && !a.applied) { a.applied = true; a.item.done = true; a.appliedAt = t; this.onUse?.(a.item); }
    const it = a.item;
    if (a.applied && it.node) {
      const since = t - a.appliedAt;
      if (it.type === 'door') {
        // swing away from the survivor around the hinge
        if (!a.dir) {
          const hinge = it.node.getWorldPosition(new THREE.Vector3());
          const leaf = new THREE.Box3().setFromObject(it.node).getCenter(new THREE.Vector3()).sub(hinge);
          const away = it.pos.clone().sub(this.pos);
          a.dir = Math.sign(leaf.z * away.x - leaf.x * away.z) || 1;
        }
        const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), a.dir * smooth(since / 0.9) * 1.6);
        it.node.quaternion.copy(q.multiply(it.home.quaternion));
        if (it.collider) { const i = this.env.colliders.indexOf(it.collider); if (i >= 0) this.env.colliders.splice(i, 1); }
      } else if (!a.held && c.bones.hand_r) {
        a.held = true;
        c.bones.hand_r.attach(it.node);
        const hand = c.bones.hand_r.getWorldPosition(new THREE.Vector3());
        const centre = new THREE.Box3().setFromObject(it.node).getCenter(new THREE.Vector3());
        const move = hand.clone().sub(centre);
        const p = it.node.getWorldPosition(new THREE.Vector3()).add(move);
        it.node.position.copy(it.node.parent.worldToLocal(p));
      }
    }
    if (t >= a.duration) {
      if (it.type !== 'door' && it.node) it.node.visible = false; // stowed
      c.handIK = null;
      this.action = null;
    }
  }

  update(dt, camMode) {
    const inp = this.input, env = this.env, c = this.c, s = this.state;
    const prevYaw = this.yaw;
    const prevLocal = s.localVel.clone();
    let mx = (inp.down('KeyD', 'ArrowRight') ? 1 : 0) - (inp.down('KeyA', 'ArrowLeft') ? 1 : 0) + inp.stick.x;
    let mz = (inp.down('KeyW', 'ArrowUp') ? 1 : 0) - (inp.down('KeyS', 'ArrowDown') ? 1 : 0) - inp.stick.y;
    const len = Math.hypot(mx, mz);
    if (len > 1) { mx /= len; mz /= len; }
    if (inp.pressed.has('KeyC')) this.crouch = !this.crouch;
    if (inp.pressed.has('KeyX')) this.jog = !this.jog;
    this.nearest = this.action ? null : this.findInteractable();
    if (inp.pressed.has('KeyE') && this.nearest && !this.airborne) this.interact(this.nearest);
    if (inp.pressed.has('KeyR') && !len && !this.airborne && !this.action) c.play('inspect');

    if (this.action) {
      this.updateAction(dt);
      this.vel.set(0, 0, 0);
    } else {
      if (len > 0.1 && c.oneShot && /inspect|jump_land/.test(c.oneShot.name)) c.oneShot = null;
      const sprint = inp.down('ShiftLeft', 'ShiftRight') && mz > 0.3;
      if (sprint) this.crouch = false;
      let max = this.crouch ? c.speedOf('crouch_walk') : sprint ? c.speedOf('sprint') : this.jog && mz > 0 ? c.speedOf('jog') : c.speedOf('walk');
      if (!this.crouch && mz < -0.1) max = c.speedOf('walk_back');
      else if (!this.crouch && !sprint && Math.abs(mx) > Math.abs(mz)) max = c.speedOf('strafe_l');
      if (this.landing > 0) { this.landing -= dt; max *= 0.55; }
      const cy = inp.yaw; // movement relative to the view
      const wish = new THREE.Vector3(Math.sin(cy) * mz - Math.cos(cy) * mx, 0, Math.cos(cy) * mz + Math.sin(cy) * mx).multiplyScalar(max);
      if (!this.airborne) {
        const k = damp(len > 0.05 ? 7 : 10, dt);
        this.vel.x += (wish.x - this.vel.x) * k;
        this.vel.z += (wish.z - this.vel.z) * k;
      }
      // facing: follow the view when moving, otherwise turn in place past a threshold
      const off = wrapAngle(inp.yaw - this.yaw);
      const moving = len > 0.05;
      if (moving) { this.yaw += off * damp(sprint ? 7 : 10, dt); s.turning = 0; }
      else if (camMode === 'fp') {
        if (Math.abs(off) > 0.6) s.turning = Math.sign(off);
        if (s.turning) { this.yaw += clamp(off, -2.4 * dt, 2.4 * dt); if (Math.abs(off) < 0.05) s.turning = 0; }
      } else {
        if (Math.abs(off) > 1.35 && Math.abs(off) < 2.4) s.turning = Math.sign(off);
        if (s.turning) { this.yaw += clamp(off, -2.2 * dt, 2.2 * dt); if (Math.abs(off) < 0.2 || Math.abs(off) > 2.6) s.turning = 0; }
      }
      if (inp.pressed.has('Space') && !this.airborne && this.jumpDelay <= 0 && !c.oneShot) {
        this.jumpDelay = Math.min(0.18, c.play('jump_start') || 0.12);
        this.crouch = false;
      }
      if (this.jumpDelay > 0) {
        this.jumpDelay -= dt;
        if (this.jumpDelay <= 0) { this.airborne = true; this.vel.y = 3.4; c.oneShot = null; }
      }
      this.pos.x += this.vel.x * dt;
      this.pos.z += this.vel.z * dt;
      env.resolve(this.pos, 0.3, this.crouch ? 1.2 : 1.75);
    }
    // vertical
    const ground = env.groundAt(this.pos.x, this.pos.z, this.pos.y);
    if (this.airborne) {
      this.vel.y -= 9.81 * dt;
      this.pos.y += this.vel.y * dt;
      if (this.pos.y <= ground && this.vel.y <= 0) {
        this.pos.y = ground; this.airborne = false; this.vel.y = 0;
        this.landing = 0.3;
        c.play('jump_land');
        this.onLand?.();
      }
    } else if (ground < this.pos.y - 0.45) {
      this.airborne = true; this.vel.y = 0;
    } else {
      this.pos.y += (ground - this.pos.y) * damp(14, dt);
    }
    this.yaw = wrapAngle(this.yaw);
    c.root.rotation.y = this.yaw;
    const sin = Math.sin(this.yaw), cos = Math.cos(this.yaw);
    // character space: +x is its left, +y (of the 2D vector) forward
    s.localVel.set(this.vel.x * cos - this.vel.z * sin, this.vel.x * sin + this.vel.z * cos);
    if (this.action && this.action.t < this.action.align) s.localVel.set(0, 0.9);
    s.accel.copy(s.localVel).sub(prevLocal).divideScalar(Math.max(dt, 1e-3)).clampScalar(-12, 12);
    s.turnRate = wrapAngle(this.yaw - prevYaw) / Math.max(dt, 1e-3);
    s.airborne = this.airborne;
    s.crouch = this.crouch;
    s.alert = !!this.nearest;
  }
}

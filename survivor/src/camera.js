// Bodycam camera rigs: handheld follow, chest-mounted first person, inspection views.
import * as THREE from 'three';
import { clamp, damp, lerp, noise1 } from './util.js';

export const MODES = ['follow', 'fp', 'orbit'];

export class CameraRig {
  constructor(env, character, controller, input) {
    this.camera = new THREE.PerspectiveCamera(60, 1, 0.05, 400);
    this.env = env; this.c = character; this.ctl = controller; this.input = input;
    this.mode = 'follow';
    this.focus = new THREE.Vector3();
    this.lag = new THREE.Vector3();
    this.yaw = input.yaw; this.pitch = input.pitch;
    this.dist = 1;
    this.time = 0; this.step = 0; this.jolt = 0;
    this.ready = false;
  }

  setMode(m) {
    this.mode = m;
    this.ready = false;
    this.c.setFirstPerson(m === 'fp');
  }

  cycle() { this.setMode(MODES[(MODES.indexOf(this.mode) + 1) % MODES.length] || 'follow'); }

  bone(name, fallbackY) {
    const b = this.c.bones[name];
    return b ? b.getWorldPosition(new THREE.Vector3()) : this.c.root.position.clone().add(new THREE.Vector3(0, fallbackY, 0));
  }

  /** still: deterministic view for QA (no noise, no lag). */
  update(dt, still = false) {
    const cam = this.camera, inp = this.input, speed = this.ctl.vel.length();
    this.time += dt;
    this.step += dt * (1.2 + speed * 0.75) * (speed > 0.2 ? 1 : 0);
    this.jolt *= Math.exp(-7 * dt);
    const k = this.ready && !still ? damp(12, dt) : 1;
    this.yaw += Math.atan2(Math.sin(inp.yaw - this.yaw), Math.cos(inp.yaw - this.yaw)) * k;
    this.pitch = lerp(this.pitch, inp.pitch, k);
    const n = still ? () => 0 : (f, s) => noise1(this.time * f, s);
    const bob = still ? 0 : Math.min(speed / 4, 1);
    const hy = Math.abs(Math.sin(this.step * Math.PI)), hx = Math.sin(this.step * Math.PI);
    const root = this.c.root.position;
    let fov = 58;

    if (this.mode === 'follow') {
      const target = root.clone().add(new THREE.Vector3(0, this.ctl.crouch ? 1.05 : 1.48, 0));
      if (!this.ready || still) this.lag.copy(target);
      else this.lag.lerp(target, damp(14, dt));
      const f = new THREE.Vector3(Math.sin(this.yaw) * Math.cos(this.pitch), Math.sin(this.pitch), Math.cos(this.yaw) * Math.cos(this.pitch));
      const right = new THREE.Vector3(-Math.cos(this.yaw), 0, Math.sin(this.yaw));
      const shoulder = this.lag.clone().addScaledVector(right, 0.42);
      const desired = shoulder.clone().addScaledVector(f, -1.75 * clamp(inp.zoom, 0.6, 2));
      desired.y = Math.max(desired.y + 0.12, this.env.heightAt(desired.x, desired.z) + 0.25);
      const free = this.env.rayFree(this.lag, desired);
      this.dist = !this.ready || free < this.dist ? free : lerp(this.dist, free, damp(3, dt));
      cam.position.copy(this.lag).lerp(desired, this.dist);
      cam.position.y += (hy - 0.6) * 0.035 * bob + n(1.7, 1) * 0.006 - this.jolt * 0.08;
      cam.position.addScaledVector(right, hx * 0.022 * bob + n(1.3, 2) * 0.006);
      cam.lookAt(shoulder.addScaledVector(f, 3));
      fov = 58 + clamp(speed - 2, 0, 3) * 2;
    } else if (this.mode === 'fp') {
      const chest = this.bone('spine_03', 1.4);
      const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), this.c.root.rotation.y);
      cam.position.copy(chest).add(new THREE.Vector3(0.06, 0.11, 0.17).applyQuaternion(q));
      cam.position.y += (hy - 0.6) * 0.015 * bob - this.jolt * 0.04;
      const pitch = clamp(this.pitch, -1.0, 0.7) - 0.05;
      cam.rotation.set(pitch, this.yaw + Math.PI, hx * 0.012 * bob, 'YXZ');
      fov = 82;
    } else {
      // orbit and fixed close-ups
      const head = this.bone('head', 1.65).add(new THREE.Vector3(0, 0.07, 0));
      let yaw = this.yaw + Math.PI, pitch = -this.pitch * 0.8, dist = 2.6 * inp.zoom;
      let target = root.clone().add(new THREE.Vector3(0, 0.98, 0));
      const by = this.c.root.rotation.y;
      if (this.mode === 'front') { yaw = by; pitch = 0.02; dist = 3.3; fov = 36; }
      else if (this.mode === 'side') { yaw = by + Math.PI / 2; pitch = 0.02; dist = 3.3; fov = 36; }
      else if (this.mode === 'face') { yaw = by + 0.35; pitch = 0.03; dist = 0.72; fov = 28; target = head.clone().add(new THREE.Vector3(0, -0.02, 0)); }
      else { fov = 42; if (inp.zoom < 0.7) target.lerp(head, clamp((0.7 - inp.zoom) / 0.35, 0, 1)); }
      cam.position.set(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)).multiplyScalar(dist).add(target);
      cam.position.y = Math.max(cam.position.y, 0.12);
      cam.lookAt(target);
    }
    if (!still && (this.mode === 'follow' || this.mode === 'fp')) {
      const shake = 0.0035 + speed * 0.0016;
      cam.rotateX(n(2.3, 4) * shake + this.jolt * 0.03);
      cam.rotateY(n(1.9, 5) * shake);
      cam.rotateZ(n(1.1, 6) * shake * 1.6);
    }
    if (Math.abs(cam.fov - fov) > 0.01) {
      cam.fov = this.ready && !still ? lerp(cam.fov, fov, damp(5, dt)) : fov;
      cam.updateProjectionMatrix();
    }
    cam.updateMatrixWorld();
    this.ready = true;
    this.focus.copy(root);
  }

  /** What the survivor's head and eyes follow. */
  lookTarget() {
    const cam = this.camera;
    if (this.mode === 'follow' || this.mode === 'fp') {
      const f = new THREE.Vector3(Math.sin(this.input.yaw), Math.sin(this.input.pitch), Math.cos(this.input.yaw));
      return this.bone('head', 1.65).addScaledVector(f, 4);
    }
    // inspection: glance at the lens when it is in front
    return cam.position.clone();
  }
}

// First-person body: movement, collision against AABBs, and the chest-mounted camera rig.
import { clamp } from './math.js';

const RADIUS = 0.28, STAND = 1.75, CROUCH = 1.15, EYE_DROP = 0.10, STEP = 0.35, GRAVITY = 9.81;

export class Player {
  constructor(colliders, spawn, onStep) {
    this.boxes = colliders;
    this.onStep = onStep;
    this.spawn = spawn;
    this.keys = new Set();
    this.touchMove = [0, 0];
    this.touchRun = false;
    this.stickRun = false;
    this.touchCrouch = false;
    this.stride = 0;      // length of one step, set by the character's gait
    this.runTime = 0;
    this.jumped = false;
    this.reset();
  }

  reset() {
    const s = this.spawn;
    this.pos = [...s.pos];
    this.vel = [0, 0, 0];
    this.yaw = this.camYaw = s.yaw || 0;
    this.pitch = this.camPitch = s.pitch || 0;
    this.roll = 0;
    this.height = STAND;
    this.smoothY = this.pos[1];
    this.phase = 0; this.bobAmp = 0;
    this.impact = 0; this.impactVel = 0;
    this.breath = 0; this.exertion = 0;
    this.t = 0;
    this.yawRate = 0;
    this.grounded = true;
    this.torch = false;
  }

  jump() {
    if (!this.grounded || this.height < 1.55) return;
    this.vel[1] = 3.1;
    this.grounded = false;
    this.jumped = true;
  }

  look(dx, dy) {
    this.yaw -= dx;
    this.pitch = clamp(this.pitch - dy, -1.35, 1.35);
  }

  // highest box top under the feet that is not above feet + STEP
  ground(x, z, feet) {
    let g = -1e9;
    const r = RADIUS * 0.75;
    for (const b of this.boxes) {
      if (b[4] > feet + STEP + 1e-4 || b[4] <= g) continue;
      const dx = x - clamp(x, b[0], b[3]), dz = z - clamp(z, b[2], b[5]);
      if (dx * dx + dz * dz < r * r) g = b[4];
    }
    return g;
  }

  // push the cylinder out of every box that overlaps its body above step height
  resolve(p, height) {
    for (let it = 0; it < 3; it++) {
      let hit = false;
      for (const b of this.boxes) {
        if (b[4] <= p[1] + STEP || b[1] >= p[1] + height) continue;
        const dx = p[0] - clamp(p[0], b[0], b[3]), dz = p[2] - clamp(p[2], b[2], b[5]), d2 = dx * dx + dz * dz;
        if (d2 >= RADIUS * RADIUS) continue;
        hit = true;
        if (d2 > 1e-10) {
          const d = Math.sqrt(d2), k = (RADIUS - d) / d;
          p[0] += dx * k; p[2] += dz * k;
        } else { // centre inside: leave by the nearest face
          const o = [p[0] - b[0] + RADIUS, b[3] - p[0] + RADIUS, p[2] - b[2] + RADIUS, b[5] - p[2] + RADIUS];
          const m = Math.min(...o), i = o.indexOf(m);
          if (i === 0) p[0] -= m; else if (i === 1) p[0] += m; else if (i === 2) p[2] -= m; else p[2] += m;
        }
      }
      if (!hit) break;
    }
  }

  ceilingClear(height) {
    const p = this.pos;
    return !this.boxes.some(b => b[4] > p[1] + STEP && b[1] < p[1] + height && b[1] > p[1] + 0.5 &&
      (p[0] - clamp(p[0], b[0], b[3])) ** 2 + (p[2] - clamp(p[2], b[2], b[5])) ** 2 < RADIUS * RADIUS);
  }

  update(dt) {
    const k = this.keys;
    this.t += dt;
    let mx = this.touchMove[0], mz = this.touchMove[1];
    if (k.has('KeyW') || k.has('ArrowUp')) mz += 1;
    if (k.has('KeyS') || k.has('ArrowDown')) mz -= 1;
    if (k.has('KeyA') || k.has('ArrowLeft')) mx -= 1;
    if (k.has('KeyD') || k.has('ArrowRight')) mx += 1;
    const len = Math.hypot(mx, mz);
    if (len > 1) { mx /= len; mz /= len; }
    const crouch = this.touchCrouch || k.has('KeyC') || k.has('ControlLeft');
    const want = crouch ? CROUCH : STAND;
    if (want < this.height || this.ceilingClear(want)) this.height += (want - this.height) * Math.min(1, dt * 7);
    const run = (this.touchRun || this.stickRun || k.has('ShiftLeft') || k.has('ShiftRight')) && !crouch && mz > 0.1;
    // running starts as a jog and opens up into a sprint
    this.runTime = run ? this.runTime + dt : 0;
    const speed = crouch ? 0.93 : run ? (this.runTime > 1.4 ? 4.4 : 3.0) : mz < -0.1 ? 1.0 : Math.abs(mx) > Math.abs(mz) ? 1.4 : 1.45;

    const sy = Math.sin(this.yaw), cy = Math.cos(this.yaw);
    const tx = (-sy * mz + cy * mx) * speed, tz = (-cy * mz - sy * mx) * speed;
    const acc = this.grounded ? Math.min(1, dt * 8) : Math.min(1, dt * 1.5);
    this.vel[0] += (tx - this.vel[0]) * acc;
    this.vel[2] += (tz - this.vel[2]) * acc;

    const p = this.pos, ox = p[0], oz = p[2];
    const n = Math.max(1, Math.ceil(Math.hypot(this.vel[0], this.vel[2]) * dt / 0.08));
    for (let i = 0; i < n; i++) {
      p[0] += this.vel[0] * dt / n;
      p[2] += this.vel[2] * dt / n;
      this.resolve(p, this.height);
      const g = this.ground(p[0], p[2], p[1]);
      if (g > p[1] && this.grounded) p[1] = g;
    }
    const g = this.ground(p[0], p[2], p[1]);
    if (this.grounded && p[1] - g <= STEP) { p[1] = g; this.vel[1] = 0; }
    else {
      this.grounded = false;
      this.vel[1] -= GRAVITY * dt;
      p[1] += this.vel[1] * dt;
      if (p[1] <= g) {
        const hard = -this.vel[1];
        p[1] = g; this.vel[1] = 0; this.grounded = true;
        this.impactVel -= clamp(hard * 0.22, 0, 1.2);
        this.onStep?.(p, clamp(hard / 3, 0.6, 1.6));
      }
    }
    if (p[1] < this.spawn.pos[1] - 30) { this.reset(); return; }

    // rig
    const moved = Math.hypot(p[0] - ox, p[2] - oz) / Math.max(dt, 1e-4);
    const stride = this.stride || (run ? 1.05 : crouch ? 0.55 : 0.72);
    const prevStep = Math.floor(this.phase / Math.PI);
    this.phase += moved * dt / stride * Math.PI;
    this.bobAmp += ((this.grounded ? clamp(moved / 1.55, 0, 1.8) : 0) - this.bobAmp) * Math.min(1, dt * 6);
    if (this.grounded && Math.floor(this.phase / Math.PI) !== prevStep && moved > 0.35) {
      this.impactVel -= (run ? 0.3 : 0.1) * (0.8 + Math.random() * 0.4);
      this.onStep?.(p, run ? 1.15 : crouch ? 0.4 : 0.75);
    }
    this.impactVel += (-this.impact * 190 - this.impactVel * 17) * dt;
    this.impact += this.impactVel * dt;
    this.exertion += ((run ? 1 : 0) - this.exertion) * Math.min(1, dt * (run ? 0.5 : 0.12));
    this.breath += dt * (1.5 + this.exertion * 2.6);

    const dy = p[1] - this.smoothY;
    this.smoothY = Math.abs(dy) > 1.2 ? p[1] : this.smoothY + dy * Math.min(1, dt * 11);

    // chest camera lags the head, rolls into turns and strafes
    const prevYaw = this.camYaw;
    const lag = 1 - Math.exp(-dt * 13);
    this.camYaw += (this.yaw - this.camYaw) * lag;
    this.camPitch += (this.pitch - this.camPitch) * lag;
    this.yawRate += ((this.camYaw - prevYaw) / Math.max(dt, 1e-4) - this.yawRate) * Math.min(1, dt * 12);
    const lateral = this.vel[0] * cy - this.vel[2] * sy;
    const rollT = clamp(this.yawRate * 0.018, -0.07, 0.07) - lateral * 0.012;
    this.roll += (rollT - this.roll) * Math.min(1, dt * 6);
  }

  camera(bodycam) {
    const t = this.t, A = this.bobAmp, ph = this.phase;
    const k = bodycam ? 1 : 0.45;
    const bobY = (Math.abs(Math.sin(ph)) - 0.6) * 0.045 * A * k;
    const bobX = Math.sin(ph) * 0.028 * A * k;
    const br = Math.sin(this.breath) * (0.004 + 0.008 * this.exertion) * k;
    // layered hand-held noise
    const nz = (f, o) => Math.sin(t * f + o) * 0.6 + Math.sin(t * f * 2.31 + o * 1.7) * 0.3 + Math.sin(t * f * 5.13 + o * 2.9) * 0.1;
    const jit = (0.0035 + 0.006 * A + 0.008 * this.exertion) * k;
    const sy = Math.sin(this.camYaw), cy = Math.cos(this.camYaw);
    return {
      pos: [this.pos[0] + cy * bobX, this.smoothY + this.height - EYE_DROP + bobY + br + this.impact * 0.14 * k, this.pos[2] - sy * bobX],
      yaw: this.camYaw + nz(1.3, 0.4) * jit + Math.sin(ph) * 0.006 * A * k,
      pitch: this.camPitch + nz(1.7, 2.1) * jit + br * 0.8 + this.impact * 0.11 * k - Math.abs(Math.cos(ph)) * 0.006 * A * k,
      roll: (this.roll + nz(0.9, 4.0) * jit * 0.8 + Math.sin(ph) * 0.009 * A) * k,
      skew: bodycam ? clamp(this.yawRate * 0.006, -0.028, 0.028) : 0,
      shutter: bodycam ? 0.55 : 0.3,
    };
  }
}

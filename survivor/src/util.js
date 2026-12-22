import * as THREE from 'three';

export const clamp = THREE.MathUtils.clamp;
export const lerp = THREE.MathUtils.lerp;
/** Frame-rate independent approach factor. */
export const damp = (rate, dt) => 1 - Math.exp(-rate * dt);
export const wrapAngle = (a) => Math.atan2(Math.sin(a), Math.cos(a));
export const smooth = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };

/** Smooth deterministic 1D value noise in [-1, 1]. */
export function noise1(x, seed = 0) {
  const h = (i) => { const s = Math.sin((i + seed * 57.13) * 127.1) * 43758.5453; return (s - Math.floor(s)) * 2 - 1; };
  const i = Math.floor(x), f = x - i;
  return lerp(h(i), h(i + 1), f * f * (3 - 2 * f));
}

const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _c = new THREE.Vector3();
const _q = new THREE.Quaternion(), _pq = new THREE.Quaternion(), _wq = new THREE.Quaternion();

/** Apply a world-space rotation to a bone and refresh its subtree. */
export function rotateWorld(bone, q) {
  bone.parent.getWorldQuaternion(_pq);
  bone.getWorldQuaternion(_wq);
  bone.quaternion.copy(_pq.invert().multiply(_q.copy(q).multiply(_wq)));
  bone.updateWorldMatrix(false, true);
}

export function setWorldQuaternion(bone, q) {
  bone.parent.getWorldQuaternion(_pq);
  bone.quaternion.copy(_pq.invert().multiply(q));
  bone.updateWorldMatrix(false, true);
}

/** Analytic two-bone IK: move `end` to `target`, keeping the current bend plane. */
export function solveTwoBone(upper, lower, end, target, weight = 1, pole = null) {
  if (weight <= 0.001) return;
  const a = upper.getWorldPosition(new THREE.Vector3());
  const b = lower.getWorldPosition(new THREE.Vector3());
  const c = end.getWorldPosition(new THREE.Vector3());
  const t = c.clone().lerp(target, weight);
  const l1 = a.distanceTo(b), l2 = b.distanceTo(c);
  const at = _a.copy(t).sub(a);
  const d = clamp(at.length(), Math.abs(l1 - l2) + 1e-4, (l1 + l2) * 0.999);
  at.normalize();
  // bend direction: current elbow/knee offset from the root-target line
  const bend = _b.copy(b).sub(a);
  bend.addScaledVector(at, -bend.dot(at));
  if (bend.lengthSq() < 1e-6 && pole) { bend.copy(pole); bend.addScaledVector(at, -bend.dot(at)); }
  bend.normalize();
  const cosA = clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1);
  const mid = a.clone().addScaledVector(at, l1 * cosA).addScaledVector(bend, l1 * Math.sqrt(1 - cosA * cosA));
  const tip = a.clone().addScaledVector(at, d);
  const q = new THREE.Quaternion().setFromUnitVectors(_c.copy(b).sub(a).normalize(), mid.clone().sub(a).normalize());
  rotateWorld(upper, q);
  lower.getWorldPosition(b); end.getWorldPosition(c);
  q.setFromUnitVectors(c.sub(b).normalize(), tip.sub(b).normalize());
  rotateWorld(lower, q);
}

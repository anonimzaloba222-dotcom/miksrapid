// Verlet secondary motion for bones named "spring_*" (straps, pack, hair).
import * as THREE from 'three';
import { rotateWorld } from './util.js';

export class Springs {
  constructor(bones) {
    this.items = [];
    const spring = bones.filter((b) => b.name.startsWith('spring_'));
    const depth = (b) => { let d = 0; while (b.parent) { d++; b = b.parent; } return d; };
    spring.sort((a, b) => depth(a) - depth(b));
    for (const bone of spring) {
      const child = bone.children.find((c) => c.isBone);
      const offset = child ? child.position.clone() : new THREE.Vector3(0, Math.max(0.06, bone.position.length()), 0);
      const hair = /hair/i.test(bone.name), pack = /pack|bag/i.test(bone.name);
      this.items.push({
        bone, offset, rest: bone.quaternion.clone(), pos: new THREE.Vector3(), prev: new THREE.Vector3(), ready: false,
        stiffness: pack ? 220 : hair ? 60 : 90, drag: pack ? 14 : 7, gravity: pack ? 1 : 4,
        limit: pack ? 0.14 : hair ? 0.5 : 0.7,
      });
    }
  }

  reset() { for (const s of this.items) s.ready = false; }

  update(dt) {
    const h = Math.min(dt, 1 / 30);
    const head = new THREE.Vector3(), rest = new THREE.Vector3(), next = new THREE.Vector3();
    for (const s of this.items) {
      s.bone.quaternion.copy(s.rest);
      s.bone.updateWorldMatrix(false, true);
      s.bone.getWorldPosition(head);
      rest.copy(s.offset).applyMatrix4(s.bone.matrixWorld);
      const len = rest.distanceTo(head);
      if (len < 1e-4) continue;
      if (!s.ready || s.pos.distanceTo(rest) > 0.6) { s.pos.copy(rest); s.prev.copy(rest); s.ready = true; }
      next.copy(s.pos).addScaledVector(s.pos.clone().sub(s.prev), Math.exp(-s.drag * h));
      next.addScaledVector(rest.clone().sub(s.pos), s.stiffness * h * h);
      next.y -= s.gravity * h * h;
      const want = rest.clone().sub(head).normalize();
      const dir = next.sub(head).normalize();
      const angle = want.angleTo(dir);
      if (angle > s.limit) dir.lerp(want, 1 - s.limit / angle).normalize();
      s.prev.copy(s.pos);
      s.pos.copy(head).addScaledVector(dir, len);
      rotateWorld(s.bone, new THREE.Quaternion().setFromUnitVectors(want, dir));
    }
  }
}

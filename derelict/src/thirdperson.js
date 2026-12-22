// Over-the-shoulder body camera: keeps the hand-held motion of the chest rig and stays out of walls.
import { cameraBasis, add, sub, scale, clamp } from './math.js';

const PAD = 0.16;

// fraction of the segment a->b that is free of boxes
function reach(boxes, a, b) {
  const d = sub(b, a);
  let t = 1;
  for (const box of boxes) {
    let lo = 0, hi = t, i = 0;
    for (; i < 3; i++) {
      const min = box[i] - PAD, max = box[i + 3] + PAD;
      if (Math.abs(d[i]) < 1e-9) { if (a[i] < min || a[i] > max) break; continue; }
      let t0 = (min - a[i]) / d[i], t1 = (max - a[i]) / d[i];
      if (t0 > t1) [t0, t1] = [t1, t0];
      lo = Math.max(lo, t0); hi = Math.min(hi, t1);
      if (lo > hi) break;
    }
    if (i === 3 && lo > 0) t = lo;   // boxes that already hold the start are ignored
  }
  return t;
}

export function makeThirdPerson(player) {
  let dist = 1;
  return (cam, dt) => {
    const pitch = clamp(cam.pitch - 0.12, -1.0, 0.7);
    const b = cameraBasis(cam.yaw, pitch, 0);
    const head = [player.pos[0], player.smoothY + player.height - 0.2, player.pos[2]];
    const want = add(add(head, scale(b.right, 0.48)), [0, 0.16, 0]);
    const shoulder = add(head, scale(sub(want, head), reach(player.boxes, head, want)));
    const far = add(shoulder, scale(b.fwd, -1.85));
    const free = reach(player.boxes, shoulder, far);
    dist = free < dist ? free : dist + (free - dist) * Math.min(1, dt * 4);
    const pos = add(shoulder, scale(b.fwd, -1.85 * dist));
    // a little of the gait bob carries over to the camera
    pos[1] += (cam.pos[1] - player.smoothY - player.height + 0.1) * 0.35;
    return { ...cam, pos, pitch, roll: cam.roll * 0.6, fov: cam.bodycam ? 92 : 80, shutter: 0.15, skew: cam.skew * 0.5,
      torchPos: add(head, add(scale(b.fwd, 0.3), [0, -0.3, 0])), tooClose: dist * 1.85 < 0.45 };
  };
}

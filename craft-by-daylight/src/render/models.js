// Персонажи: собственные модели из примитивов на простом скелете и процедурные анимации.
import * as THREE from 'three';

const cache = new Map();
function mat(color, rough = 0.8, metal = 0, extra) {
  const key = `${color}:${rough}:${metal}:${extra ? JSON.stringify(extra) : ''}`;
  if (!cache.has(key)) cache.set(key, new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal, ...extra }));
  return cache.get(key);
}
const geo = {
  capsule: (r, l) => new THREE.CapsuleGeometry(r, l, 4, 10),
  sphere: (r) => new THREE.SphereGeometry(r, 16, 12),
  box: (x, y, z) => new THREE.BoxGeometry(x, y, z),
};
function mesh(parent, g, m, x = 0, y = 0, z = 0) {
  const o = new THREE.Mesh(g, m);
  o.position.set(x, y, z); o.castShadow = true;
  parent.add(o);
  return o;
}
function joint(parent, x, y, z) { const o = new THREE.Group(); o.position.set(x, y, z); parent.add(o); return o; }

function limb(parent, x, y, len, r, upper, lower, end, endGeo) {
  const a = joint(parent, x, y, 0);
  mesh(a, geo.capsule(r, len - r), upper, 0, -len / 2, 0);
  const b = joint(a, 0, -len, 0);
  mesh(b, geo.capsule(r * 0.85, len - r), lower, 0, -len / 2, 0);
  const hand = joint(b, 0, -len, 0);
  mesh(hand, endGeo, end, 0, 0, 0);
  return { a, b, hand };
}

// модель смотрит вдоль +Z
function rig({ torso, hips, arm, forearm, hand, thigh, shin, boot, bulk = 1 }) {
  const root = new THREE.Group();
  const body = joint(root, 0, 0, 0);
  const pelvis = joint(body, 0, 0.95, 0);
  mesh(pelvis, geo.capsule(0.15 * bulk, 0.1), hips).scale.set(1.1, 0.8, 0.8);
  const spine = joint(pelvis, 0, 0.08, 0);
  const chest = mesh(spine, geo.capsule(0.19 * bulk, 0.3), torso, 0, 0.28, 0);
  chest.scale.set(1.15, 1, 0.75);
  const neck = joint(spine, 0, 0.62, 0);
  mesh(neck, geo.capsule(0.06, 0.06), hand, 0, 0.03, 0);
  const head = joint(neck, 0, 0.1, 0);
  const armL = limb(spine, 0.28 * bulk, 0.52, 0.3, 0.068 * bulk, arm, forearm, hand, geo.sphere(0.06 * bulk));
  const armR = limb(spine, -0.28 * bulk, 0.52, 0.3, 0.068 * bulk, arm, forearm, hand, geo.sphere(0.06 * bulk));
  const legL = limb(pelvis, 0.12 * bulk, -0.02, 0.44, 0.09 * bulk, thigh, shin, boot, geo.box(0.14 * bulk, 0.1, 0.27));
  const legR = limb(pelvis, -0.12 * bulk, -0.02, 0.44, 0.09 * bulk, thigh, shin, boot, geo.box(0.14 * bulk, 0.1, 0.27));
  legL.hand.children[0].position.set(0, -0.02, 0.06); legR.hand.children[0].position.set(0, -0.02, 0.06);
  return { root, body, pelvis, spine, neck, head, armL, armR, legL, legR, phase: 0, pose: 'idle' };
}

export function makeSurvivor(look) {
  const skin = mat(look.skin, 0.6), coat = mat(look.coat, 0.85), pants = mat(look.pants, 0.9), boot = mat(0x241a14, 0.5), hair = mat(look.hair, 0.7);
  const r = rig({ torso: coat, hips: pants, arm: coat, forearm: coat, hand: skin, thigh: pants, shin: pants, boot });
  const h = r.head;
  mesh(h, geo.sphere(0.135), skin, 0, 0.07, 0).scale.set(0.92, 1.1, 0.96);
  for (const x of [-0.045, 0.045]) { mesh(h, geo.sphere(0.022), mat(0xf4efe8, 0.3), x, 0.09, 0.112); mesh(h, geo.sphere(0.011), mat(0x15100c, 0.2), x, 0.09, 0.132); }
  mesh(h, geo.sphere(0.025), skin, 0, 0.05, 0.13);
  mesh(h, geo.box(0.06, 0.012, 0.01), mat(0x7a3b34, 0.6), 0, 0.0, 0.122);
  mesh(h, new THREE.SphereGeometry(0.148, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.55), hair, 0, 0.095, -0.012).rotation.x = -0.28;
  if (look.id === 'lina' || look.id === 'vera') mesh(h, geo.capsule(0.07, 0.16), hair, 0, -0.01, -0.1);
  if (look.id === 'oleg') mesh(h, geo.sphere(0.075), hair, 0, -0.02, 0.075).scale.set(1.2, 0.7, 0.6);
  if (look.id === 'taras') mesh(h, geo.box(0.3, 0.04, 0.32), mat(0x2b2b30, 0.9), 0, 0.2, 0.02);
  // пуговицы, ремень и сумка
  for (let i = 0; i < 3; i++) mesh(r.spine, geo.sphere(0.018), mat(0xb09050, 0.3, 0.8), 0, 0.2 + i * 0.12, 0.147);
  mesh(r.spine, geo.box(0.42, 0.06, 0.28), boot, 0, 0.05, 0);
  mesh(r.pelvis, geo.box(0.16, 0.18, 0.08), mat(0x4d3a26, 0.8), 0.2, -0.02, -0.08);
  return r;
}

export function makeKiller(id) {
  const knight = id === 'knight';
  const steel = mat(0x8d96a0, 0.34, 0.85), dark = mat(0x3c424a, 0.45, 0.8), leather = mat(0x241c18, 0.6), flesh = mat(0x9a7a62, 0.7);
  const shirt = mat(0x5b5248, 0.95), apron = mat(0xb9ae99, 0.9), blood = mat(0x4f0a0a, 0.25), sack = mat(0xa08a62, 1);
  const r = knight
    ? rig({ torso: steel, hips: dark, arm: steel, forearm: dark, hand: dark, thigh: dark, shin: steel, boot: steel, bulk: 1.18 })
    : rig({ torso: shirt, hips: leather, arm: flesh, forearm: flesh, hand: flesh, thigh: leather, shin: leather, boot: leather, bulk: 1.3 });
  const h = r.head;
  if (knight) {
    mesh(h, new THREE.CylinderGeometry(0.15, 0.17, 0.3, 14), steel, 0, 0.09, 0);
    mesh(h, new THREE.SphereGeometry(0.15, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2), steel, 0, 0.24, 0);
    mesh(h, geo.box(0.22, 0.035, 0.04), mat(0x05070a, 1), 0, 0.12, 0.15);
    for (const x of [-0.055, 0.055]) mesh(h, geo.sphere(0.017), mat(0x200500, 1, 0, { emissive: 0xff5a2a, emissiveIntensity: 3 }), x, 0.12, 0.168);
    mesh(h, geo.box(0.03, 0.12, 0.3), mat(0x701818, 0.8), 0, 0.33, -0.02);
    for (const x of [-0.33, 0.33]) mesh(r.spine, geo.sphere(0.13), steel, x, 0.53, 0).scale.y = 0.75;
    const cape = mesh(r.spine, new THREE.PlaneGeometry(0.62, 1.25, 3, 6), mat(0x4a1414, 0.95, 0, { side: THREE.DoubleSide }), 0, 0.0, -0.21);
    cape.rotation.x = 0.1;
    r.cape = cape;
    // меч и щит
    const sw = joint(r.armR.hand, 0, 0, 0);
    mesh(sw, geo.box(0.05, 0.05, 0.16), leather, 0, 0, 0);
    mesh(sw, geo.box(0.24, 0.05, 0.04), dark, 0, 0, 0.09);
    mesh(sw, geo.box(0.085, 0.022, 0.95), steel, 0, 0, 0.6);
    mesh(sw, geo.box(0.087, 0.026, 0.25), blood, 0, 0, 0.93);
    const sh = joint(r.armL.b, 0.09, -0.15, 0.03);
    mesh(sh, geo.box(0.06, 0.62, 0.42), dark);
    mesh(sh, geo.box(0.07, 0.5, 0.06), mat(0x8a2424, 0.6, 0.3), 0.005, 0, 0);
    mesh(sh, geo.sphere(0.06), steel, 0.04, 0.02, 0);
  } else {
    mesh(h, geo.sphere(0.175), sack, 0, 0.08, 0).scale.set(0.95, 1.12, 0.95);
    for (const x of [-0.06, 0.06]) mesh(h, geo.sphere(0.028), mat(0x080302, 1, 0, { emissive: 0x551100, emissiveIntensity: 1.4 }), x, 0.11, 0.148);
    for (let i = -3; i <= 3; i++) mesh(h, geo.box(0.01, 0.05, 0.012), leather, i * 0.028, 0.01, 0.163 - Math.abs(i) * 0.006).rotation.z = i % 2 ? 0.5 : -0.5;
    mesh(h, new THREE.TorusGeometry(0.11, 0.018, 6, 16), leather, 0, -0.06, 0).rotation.x = Math.PI / 2;
    mesh(r.spine, geo.box(0.46, 0.62, 0.04), apron, 0, 0.16, 0.2);
    mesh(r.pelvis, geo.box(0.44, 0.45, 0.03), apron, 0, -0.18, 0.19);
    for (const [x, y, s] of [[0.1, 0.25, 0.08], [-0.12, 0.05, 0.11], [0.02, -0.05, 0.06]]) mesh(r.spine, geo.sphere(s), blood, x, y, 0.21).scale.z = 0.12;
    const cl = joint(r.armR.hand, 0, 0, 0);
    mesh(cl, new THREE.CylinderGeometry(0.03, 0.035, 0.2, 8), leather, 0, 0, 0.02).rotation.x = Math.PI / 2;
    mesh(cl, geo.box(0.035, 0.24, 0.36), steel, 0, -0.04, 0.3);
    mesh(cl, geo.box(0.038, 0.07, 0.36), blood, 0, -0.14, 0.3);
  }
  r.root.scale.setScalar(1.18);
  return r;
}

const J = ['pelvis', 'spine', 'neck'];
// Задаёт позу; суставы плавно тянутся к цели, поэтому переходы мягкие.
export function animate(r, pose, speed, dt, time, prog = 0) {
  r.phase += speed * dt * (pose === 'crouch' ? 3.4 : 2.1);
  const s = Math.sin(r.phase), c = Math.cos(r.phase);
  const P = { bodyY: 0, bodyRx: 0, bodyRz: 0, pelvis: [0, 0, 0], spine: [0, 0, 0], neck: [0, 0, 0], aL: [0, 0, 0.1], aR: [0, 0, -0.1], eL: -0.15, eR: -0.15, lL: 0, lR: 0, kL: 0, kR: 0 };
  const breathe = Math.sin(time * 2) * 0.02;
  const moving = speed > 0.15;
  const gait = () => {
    const amp = Math.min(1, speed / 3.6), run = speed > 3;
    P.lL = s * (0.35 + amp * 0.6); P.lR = -P.lL;
    P.kL = Math.max(0, -c) * (0.4 + amp) + 0.05; P.kR = Math.max(0, c) * (0.4 + amp) + 0.05;
    P.aL = [-s * (0.3 + amp * 0.8), 0, 0.12]; P.aR = [s * (0.3 + amp * 0.8), 0, -0.12];
    P.eL = P.eR = run ? -1.3 : -0.35;
    P.spine = [run ? 0.22 : 0.05, s * 0.12, 0];
    P.bodyY = Math.abs(c) * (run ? 0.07 : 0.035);
  };
  switch (pose) {
    case 'crouch':
      P.bodyY = -0.35; P.spine = [0.6, 0, 0]; P.neck = [-0.45, 0, 0];
      P.lL = -1.0 + (moving ? s * 0.4 : 0); P.lR = -1.0 - (moving ? s * 0.4 : 0); P.kL = P.kR = 1.6;
      P.aL = [-0.4, 0, 0.2]; P.aR = [-0.4, 0, -0.2]; P.eL = P.eR = -0.9;
      break;
    case 'injured':
      gait(); P.spine = [0.35, P.spine[1], 0.08]; P.aR = [-0.5, 0, 0.35]; P.eR = -1.7;
      if (!moving) P.bodyY = breathe * 2;
      break;
    case 'crawl':
      P.bodyRx = 1.45; P.bodyY = -0.02; P.neck = [-1.0, 0, 0];
      P.aL = [-2.6 + s * 0.4, 0, 0.3]; P.aR = [-2.6 - s * 0.4, 0, -0.3]; P.eL = P.eR = -0.5;
      P.lL = s * 0.2; P.lR = -s * 0.2; P.kL = P.kR = 0.3;
      break;
    case 'carried':
      P.bodyRx = 1.3; P.bodyY = 0.55;
      P.aL = [-2.5 + Math.sin(time * 9) * 0.5, 0, 0.3]; P.aR = [-2.5 - Math.sin(time * 9) * 0.5, 0, -0.3];
      P.lL = Math.sin(time * 8) * 0.5; P.lR = -P.lL; P.kL = P.kR = 0.6;
      break;
    case 'hooked': {
      P.bodyY = 0.62; P.spine = [-0.08, 0, Math.sin(time * 1.3) * 0.05]; P.neck = [0.55, 0, 0.2];
      P.aL = [0.1, 0, 0.45]; P.aR = [0.1, 0, -0.45];
      const kick = Math.max(0, Math.sin(time * 0.9)) * Math.sin(time * 7) * 0.5;
      P.lL = kick; P.lR = -kick; P.kL = 0.35 + Math.abs(kick); P.kR = 0.2;
      break;
    }
    case 'repair':
    case 'heal':
      P.bodyY = -0.42; P.spine = [0.45, 0, 0]; P.neck = [0.15, 0, 0];
      P.lL = -1.5; P.kL = 1.6; P.lR = 0.15; P.kR = 1.75;
      P.aL = [-1.1 + Math.sin(time * 7) * 0.18, 0, 0.1]; P.aR = [-1.1 + Math.cos(time * 9) * 0.22, 0, -0.1]; P.eL = P.eR = -0.6;
      break;
    case 'reach':
      P.aL = [-2.2 + Math.sin(time * 6) * 0.15, 0, 0.1]; P.aR = [-2.2 - Math.sin(time * 6) * 0.15, 0, -0.1]; P.spine = [0.1, 0, 0];
      break;
    case 'vault':
      P.bodyY = Math.sin(prog * Math.PI) * 0.7; P.spine = [0.5, 0, 0];
      P.lL = -1.6 * Math.sin(prog * Math.PI); P.kL = 1.4; P.lR = 0.8 * Math.sin(prog * Math.PI); P.kR = 0.9;
      P.aL = [-1.4, 0, 0.5]; P.aR = [-0.8, 0, -0.5];
      break;
    case 'carry':
      gait(); P.aL = [-2.7, 0, -0.15]; P.eL = -0.9;
      break;
    case 'attack': {
      gait();
      const w = prog; // 0..1: замах, затем удар
      const x = w < 0.45 ? -2.9 * (w / 0.45) : -2.9 + 2.6 * Math.min(1, (w - 0.45) / 0.3);
      P.aR = [x, 0, -0.25]; P.eR = w < 0.45 ? -1.1 : -0.15; P.spine = [w < 0.45 ? -0.15 : 0.45, w < 0.45 ? -0.5 : 0.45, 0];
      break;
    }
    case 'stun':
      P.spine = [-0.3 + Math.sin(time * 9) * 0.1, Math.sin(time * 6) * 0.2, 0]; P.neck = [0.3, Math.sin(time * 12) * 0.4, 0];
      P.aL = [-2.3, 0, -0.35]; P.aR = [-2.3, 0, 0.35]; P.eL = P.eR = -1.9; P.kL = P.kR = 0.35; P.lL = -0.2;
      break;
    case 'break':
      P.lR = -1.2 * Math.max(0, Math.sin(time * 5)); P.kR = 0.5; P.spine = [-0.1, 0, 0]; P.aL = [-0.4, 0, 0.5]; P.aR = [-0.4, 0, -0.5];
      break;
    case 'sit':
      P.bodyY = -0.5; P.lL = -1.5; P.lR = -1.35; P.kL = 1.5; P.kR = 1.3;
      P.spine = [0.18 + breathe, 0, 0]; P.aL = [-0.6, 0, 0.05]; P.aR = [-0.6, 0, -0.05]; P.eL = P.eR = -0.9;
      P.neck = [0.05, Math.sin(time * 0.4 + r.root.position.x * 3) * 0.4, 0];
      break;
    default:
      if (moving) gait(); else { P.spine = [breathe, 0, 0]; P.neck = [0, Math.sin(time * 0.5) * 0.25, 0]; P.aL = [0, 0, 0.1 + breathe]; P.aR = [0, 0, -0.1 - breathe]; }
  }
  const k = 1 - Math.exp(-dt * 16);
  const to = (o, key, v) => { o[key] += (v - o[key]) * k; };
  to(r.body.position, 'y', P.bodyY); to(r.body.rotation, 'x', P.bodyRx); to(r.body.rotation, 'z', P.bodyRz);
  for (const n of J) { to(r[n].rotation, 'x', P[n][0]); to(r[n].rotation, 'y', P[n][1]); to(r[n].rotation, 'z', P[n][2]); }
  for (const [limbs, v] of [[r.armL, P.aL], [r.armR, P.aR]]) { to(limbs.a.rotation, 'x', v[0]); to(limbs.a.rotation, 'y', v[1]); to(limbs.a.rotation, 'z', v[2]); }
  to(r.armL.b.rotation, 'x', P.eL); to(r.armR.b.rotation, 'x', P.eR);
  to(r.legL.a.rotation, 'x', P.lL); to(r.legR.a.rotation, 'x', P.lR); to(r.legL.b.rotation, 'x', P.kL); to(r.legR.b.rotation, 'x', P.kR);
  if (r.cape) r.cape.rotation.x = 0.1 + Math.min(0.7, speed * 0.13) + Math.sin(time * 3) * 0.03;
}

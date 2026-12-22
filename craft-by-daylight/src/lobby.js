// Лобби: ночная поляна с костром. Палец вращает камеру, касание героя выбирает его.
import * as THREE from 'three';
import { makeSurvivor, makeKiller, animate } from './render/models.js';
import { glowTexture, sprite, Batch } from './render/world.js';
import { makeRain, LightPool } from './render/effects.js';
import { SURVIVORS } from './sim/data.js';

export function createLobby(M, envMap, quality) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x070b16);
  scene.fog = new THREE.FogExp2(0x070b16, 0.055);
  scene.environment = envMap; scene.environmentIntensity = 0.35;
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 120);
  const glow = glowTexture();
  scene.add(new THREE.HemisphereLight(0x5a6f9c, 0x1a120c, 0.7));
  const moon = new THREE.DirectionalLight(0x8aa4d8, 0.8); moon.position.set(-8, 12, 6); scene.add(moon);
  const fire = new THREE.PointLight(0xff8830, 30, 18, 1.5); fire.position.set(0, 1.1, 0); scene.add(fire);
  if (quality.shadow) { fire.castShadow = true; fire.shadow.mapSize.set(512, 512); fire.shadow.bias = -0.004; }

  const ground = new THREE.Mesh(new THREE.CircleGeometry(40, 48), M.ground);
  const uv = ground.geometry.attributes.uv; for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * 20, uv.getY(i) * 20);
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);

  const b = new Batch();
  let seed = 9; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 11; i++) { const a = (i / 11) * Math.PI * 2; b.add(M.stone, new THREE.DodecahedronGeometry(0.17 + rnd() * 0.07), Math.cos(a) * 0.72, 0.1, Math.sin(a) * 0.72); }
  for (let i = 0; i < 5; i++) { const a = (i / 5) * Math.PI * 2; b.add(M.wood, new THREE.CylinderGeometry(0.08, 0.1, 1.1, 7), Math.cos(a) * 0.22, 0.34, Math.sin(a) * 0.22, 0, Math.sin(a) * 0.95, -Math.cos(a) * 0.95); }
  // ели кругом и особняк за ними
  for (let i = 0; i < 90; i++) {
    const a = rnd() * Math.PI * 2, r = 9 + rnd() * 17, x = Math.cos(a) * r, z = Math.sin(a) * r;
    if (z < -12 && Math.abs(x) < 9) continue;
    const h = 3 + rnd() * 4;
    b.cyl(M.wood, 0.12, 0.2, h * 0.4, x, h * 0.2, z, 6);
    for (let k = 0; k < 4; k++) b.cyl(M.leaf, 0, (1.4 - k * 0.27) * (h / 5), h * 0.32, x, h * (0.35 + k * 0.18), z, 8);
  }
  b.box(M.brick, 14, 6, 3, 0, 3, -20); b.box(M.brick, 3.4, 9, 3.4, -7, 4.5, -19.6); b.box(M.brick, 3.4, 8, 3.4, 7, 4, -19.6);
  for (const [x, h] of [[-7, 9], [7, 8]]) b.cyl(M.roof, 0, 2.7, 3.4, x, h + 1.7, -19.6, 4);
  b.cyl(M.roof, 0, 6, 3, 0, 7.4, -20, 4);
  for (const x of [-7, -4.5, -2, 2, 4.5, 7]) for (const y of [2, 4.6]) if (rnd() > 0.35) b.box(M.bulb, 0.55, 0.9, 0.05, x, y, Math.abs(x) === 7 ? -17.85 : -18.45);
  // брёвна-сиденья
  const seats = [-2.35, -0.8, 0.8, 2.35].map((o) => { const a = Math.PI / 2 + o * 0.8; return { x: Math.cos(a) * 2.1, z: Math.sin(a) * 2.1 - 0.2, a }; });
  for (const s of seats) b.add(M.wood, new THREE.CylinderGeometry(0.24, 0.24, 1.2, 10), s.x, 0.24, s.z, Math.PI / 2 - s.a, 0, Math.PI / 2);
  b.build(scene, true);

  const chars = SURVIVORS.map((c, i) => {
    const r = makeSurvivor(c), s = seats[i];
    r.root.position.set(s.x, 0, s.z); r.root.rotation.y = Math.atan2(-s.x, -s.z); r.root.userData.id = c.id;
    scene.add(r.root);
    return r;
  });
  const killers = { butcher: makeKiller('butcher'), knight: makeKiller('knight') };
  for (const [id, r] of Object.entries(killers)) {
    r.root.position.set(id === 'butcher' ? -2.6 : 2.6, 0, -3.4); r.root.rotation.y = Math.atan2(-r.root.position.x, -r.root.position.z);
    r.root.userData.id = id; scene.add(r.root);
  }

  const marker = new THREE.Mesh(new THREE.TorusGeometry(0.55, 0.025, 6, 40), new THREE.MeshBasicMaterial({ color: 0xffa843 }));
  marker.rotation.x = Math.PI / 2; marker.position.y = 0.04; scene.add(marker);
  const flames = Array.from({ length: 14 }, (_, i) => { const s = sprite(glow, i % 3 ? 0xff6a18 : 0xffc050, 0.8, 0.7); scene.add(s); return s; });
  const sparks = Array.from({ length: 24 }, () => { const s = sprite(glow, 0xffb060, 0.07, 1); s.userData = { o: Math.random(), a: Math.random() * 6.28 }; scene.add(s); return s; });
  const halo = sprite(glow, 0xff7a20, 5, 0.25); halo.position.y = 0.8; scene.add(halo);
  const moonS = sprite(glow, 0xcfe0ff, 6, 0.8); moonS.position.set(-18, 20, -40); moonS.material.fog = false; scene.add(moonS);
  const rain = quality.level > 0 ? makeRain(Math.round(quality.rain * 0.35)) : null;
  if (rain) scene.add(rain);
  const pool = new LightPool(scene, 1);
  const windows = [{ pos: new THREE.Vector3(0, 3, -17), color: 0xffa050, k: 1.2 }];

  const orbit = { yaw: 0, pitch: 0.3, dist: 7.4, vyaw: 0, focus: 0 };
  const ray = new THREE.Raycaster();
  let selected = 'vera';

  return {
    scene, camera,
    select(id) { selected = id; },
    drag(dx, dy) { orbit.vyaw = dx * 0.005; orbit.yaw = Math.max(-1.5, Math.min(1.5, orbit.yaw + dx * 0.005)); orbit.pitch = Math.max(0.1, Math.min(0.7, orbit.pitch + dy * 0.003)); },
    pick(x, y) {
      ray.setFromCamera(new THREE.Vector2((x / innerWidth) * 2 - 1, -(y / innerHeight) * 2 + 1), camera);
      const hit = ray.intersectObjects([...chars.map((c) => c.root), ...Object.values(killers).map((k) => k.root)], true)[0];
      let o = hit?.object;
      while (o && !o.userData.id) o = o.parent;
      return o?.userData.id || null;
    },
    update(dt, time) {
      orbit.vyaw *= Math.exp(-dt * 4);
      const sway = Math.sin(time * 0.12) * 0.06;
      // на широком экране сцена сдвинута вправо, чтобы меню слева её не закрывало
      const shift = camera.aspect > 1.4 ? -1.5 : 0;
      const yaw = orbit.yaw + sway;
      camera.position.set(Math.sin(yaw) * orbit.dist * Math.cos(orbit.pitch) + Math.cos(yaw) * shift, 0.6 + orbit.dist * Math.sin(orbit.pitch), Math.cos(yaw) * orbit.dist * Math.cos(orbit.pitch) - Math.sin(yaw) * shift);
      camera.lookAt(Math.cos(yaw) * shift, 0.9, -Math.sin(yaw) * shift - 0.4);
      chars.forEach((c) => animate(c, 'sit', 0, dt, time + c.root.position.x));
      Object.values(killers).forEach((k) => animate(k, 'idle', 0, dt, time + k.root.position.x));
      const sel = chars.find((c) => c.root.userData.id === selected)?.root || killers[selected]?.root;
      marker.visible = !!sel;
      if (sel) { marker.position.x = sel.position.x; marker.position.z = sel.position.z; marker.rotation.z = time; }
      fire.intensity = 28 + Math.sin(time * 13) * 3 + Math.sin(time * 29) * 2;
      flames.forEach((s, i) => {
        const q = (time * (0.9 + (i % 5) * 0.13) + i * 0.29) % 1;
        s.position.set(Math.sin(i * 2.4 + time * 2) * 0.22 * (1 - q), 0.25 + q * 1.25, Math.cos(i * 1.7 + time * 2.4) * 0.22 * (1 - q));
        s.scale.setScalar(0.75 * (1 - q) + 0.12); s.material.opacity = 0.75 * (1 - q);
      });
      sparks.forEach((s) => {
        const q = (time * 0.35 + s.userData.o) % 1;
        s.position.set(Math.cos(s.userData.a + time) * q * 0.9, 0.5 + q * 3.2, Math.sin(s.userData.a + time * 1.3) * q * 0.9);
        s.material.opacity = 1 - q;
      });
      if (rain) { rain.material.uniforms.time.value = time; rain.material.uniforms.center.value.copy(camera.position); }
      pool.update(windows, camera.position.clone().setZ(-10), time);
    },
  };
}

// Матч на экране: камера, персонажи, свет, кат-сцены и связь управления с правилами.
import * as THREE from 'three';
import { Game, NEED_GENS, dist } from './sim/game.js';
import { Bots } from './sim/ai.js';
import { buildWorld, glowTexture, sprite } from './render/world.js';
import { makeSurvivor, makeKiller, animate } from './render/models.js';
import { makeRain, LightPool } from './render/effects.js';
import { sfx, setRain } from './audio.js';
import { levelOf } from './sim/data.js';

const lerpAngle = (a, b, k) => a + Math.atan2(Math.sin(b - a), Math.cos(b - a)) * k;

export function createMatch(M, envMap, quality, profile, settings, seed) {
  const role = profile.role;
  const game = new Game({ seed, player: role === 'killer' ? 'killer' : 0, survivor: profile.survivor, killer: profile.killer, perks: profile.perks });
  const bots = new Bots(game, profile.difficulty);
  const scene = new THREE.Scene();
  const fogColor = new THREE.Color(0x0a1020);
  scene.background = fogColor.clone(); scene.fog = new THREE.FogExp2(fogColor, 0.028);
  scene.environment = envMap; scene.environmentIntensity = 0.45;
  const camera = new THREE.PerspectiveCamera(62, 1, 0.1, 110);
  const hemi = new THREE.HemisphereLight(0x93a8da, 0x4a3628, 1.9); scene.add(hemi);
  const moon = new THREE.DirectionalLight(0xa8c0f0, 1.8); scene.add(moon, moon.target);
  if (quality.shadow) {
    moon.castShadow = true; moon.shadow.mapSize.set(quality.shadow, quality.shadow); moon.shadow.bias = -0.002; moon.shadow.normalBias = 0.04;
    Object.assign(moon.shadow.camera, { left: -17, right: 17, top: 17, bottom: -17, near: 1, far: 60 });
    moon.shadow.camera.updateProjectionMatrix();
  }
  const world = buildWorld(scene, game, M, quality.level);
  const pool = new LightPool(scene, quality.lights);
  const lantern = new THREE.PointLight(0xbfd0ff, 4, 9, 1.4); scene.add(lantern);
  const rain = makeRain(quality.rain, [9.6, 7.6, 42.4, 32.4]); scene.add(rain); setRain(true);
  const glow = glowTexture();

  const sRigs = game.survivors.map((s) => { const r = makeSurvivor(s.look); scene.add(r.root); r.root.position.set(s.x, 0, s.y); return r; });
  const kRig = makeKiller(game.killer.def.id); scene.add(kRig.root);
  const redStain = sprite(glow, 0xff1808, 1.6, 0.7); scene.add(redStain);
  const marks = Array.from({ length: 40 }, () => { const s = sprite(glow, 0xff2a10, 0.45, 0); scene.add(s); return s; });

  const lightSources = [
    ...world.lampPos.map((pos) => ({ pos, color: 0xffa860, k: 1 })),
    ...world.flames.filter((f) => f[1] < 1).map(([x, y, z]) => ({ pos: new THREE.Vector3(x, y + 0.5, z + (z < 20 ? 0.3 : -0.3)), color: 0xff6a20, k: 0.55 })),
    ...game.gens.map((g, i) => ({ pos: world.gens[i].light, color: 0xffb050, k: 0, gen: g })),
  ];

  const me = () => (role === 'killer' ? game.killer : game.survivors[0]);
  let spectate = 0;
  const focusEntity = () => {
    if (role === 'killer') return game.killer;
    const s = game.survivors[0];
    if (s.state !== 'dead' && s.state !== 'escaped') return s;
    const alive = game.alive();
    return alive[spectate % Math.max(1, alive.length)] || s;
  };
  const cam = { yaw: role === 'killer' ? Math.PI / 2 : Math.atan2(20 - me().y, 26 - me().x), pitch: 0.34, dist: 4, shake: 0 };
  const camPos = new THREE.Vector3(), target = new THREE.Vector3(), tmp = new THREE.Vector3();
  let cine = { type: 'intro', t: 0, dur: 4.5 };
  const hud = { messages: [], flash: 0, lightning: 0, nextLightning: 6, heart: 0, stepT: 0, genT: 0, paused: false, finished: null, endT: 0, crouch: false, hurt: 0, result: null };
  const say = (text, kind = '') => hud.messages.push({ text, kind });

  function handleEvents() {
    const p = me();
    for (const e of game.events) {
      const mine = e.who === p;
      const d = (o) => (o ? Math.max(0.15, 1 - dist(o, focusEntity()) / 30) : 1);
      switch (e.type) {
        case 'swing': sfx.swing(); break;
        case 'hit': sfx.hit(); if (mine) { hud.hurt = 1; cam.shake = 0.35; navigator.vibrate?.(180); } say(`${e.who.name}: ранен`, 'bad'); break;
        case 'down': sfx.down(); if (mine) { hud.hurt = 1; cam.shake = 0.5; navigator.vibrate?.(300); } say(`${e.who.name} на земле`, 'bad'); break;
        case 'pickup': say(`${game.killer.name} поднимает: ${e.who.name}`); break;
        case 'hooked': sfx.hooked(); navigator.vibrate?.(250); say(`${e.who.name} на крюке`, 'bad'); cine = { type: 'hook', t: 0, dur: 3, victim: e.who, hook: e.hook }; break;
        case 'unhooked': say(`${e.who.name} снят с крюка`, 'good'); break;
        case 'healed': say(`${e.who.name}: вылечен`, 'good'); break;
        case 'death': sfx.death(); say(`${e.who.name} не дожил до рассвета`, 'bad'); break;
        case 'escaped': sfx.escaped(); say(`${e.who.name} сбежал из усадьбы`, 'good'); break;
        case 'escapeGrip': say(`${e.who.name} вырывается!`, 'good'); break;
        case 'skill': if (mine) sfx.skill(); break;
        case 'skillOk': if (mine) sfx.skillOk(); break;
        case 'boom': sfx.boom(); say('Генератор взорвался!', 'bad'); break;
        case 'genDone': sfx.genDone(); say(`Генератор запущен: ${game.gensDone} из ${NEED_GENS}`, 'good'); break;
        case 'power': sfx.power(); say('Ворота под напряжением. Открывайте!', 'good'); break;
        case 'gateOpen': sfx.gate(); say('Ворота открыты. У вас две минуты!', 'good'); break;
        case 'drop': sfx.drop(); cam.shake = Math.max(cam.shake, 0.2 * d(e.pallet)); break;
        case 'stun': say(`${game.killer.name} оглушён`, 'good'); break;
        case 'break': sfx.break(); break;
        case 'kick': sfx.kick(); break;
        case 'item': if (mine) say(e.who.item.type === 'medkit' ? 'Найдена аптечка' : 'Найден набор инструментов', 'good'); break;
        default: break;
      }
    }
    game.events.length = 0;
  }

  function applyInput(input) {
    const p = me(), inp = p.input;
    cam.yaw += input.lookX * 0.0052 * settings.sens;
    cam.pitch = Math.max(0.02, Math.min(0.95, cam.pitch + input.lookY * 0.004 * settings.sens));
    const fx = Math.cos(cam.yaw), fz = Math.sin(cam.yaw);
    inp.mx = -fz * input.x + fx * -input.y;
    inp.my = fx * input.x + fz * -input.y;
    if (role === 'killer') {
      inp.face = cam.yaw;
      inp.attack = input.held.attack || !!input.taps.attack;
      inp.action = input.held.action || !!input.taps.action;
    } else {
      if (input.taps.crouch) hud.crouch = !hud.crouch;
      if (input.taps.run) hud.runLock = !hud.runLock;
      const wantRun = settings.runToggle ? hud.runLock : input.held.run;
      // джойстик до упора — тоже бег
      inp.run = wantRun || Math.hypot(input.x, input.y) > 0.98;
      inp.crouch = hud.crouch && !input.held.run;
      // бросить доску и перелезть можно одним касанием, остальное — удержанием
      inp.action = input.held.action || !!input.taps.action;
      inp.item = input.held.item;
      if (input.taps.skill) inp.skill = true;
      if (p.state === 'carried') inp.skill = input.held.skill || !!input.taps.skill;
    }
  }

  const poseOf = (s) => {
    if (s.state === 'hooked') return 'hooked';
    if (s.state === 'carried') return 'carried';
    if (s.state === 'downed') return 'crawl';
    if (s.vault > 0) return 'vault';
    if (s.action) return s.action.type === 'unhook' || s.action.type === 'gate' ? 'reach' : 'repair';
    if (s.crouch) return 'crouch';
    return s.state === 'injured' ? 'injured' : 'idle';
  };

  function updateModels(dt, time) {
    const k = game.killer;
    game.survivors.forEach((s, i) => {
      const r = sRigs[i], o = r.root;
      o.visible = s.state !== 'dead' && s.state !== 'escaped';
      if (!o.visible) return;
      let x = s.x, y = 0, z = s.y, rot = Math.PI / 2 - s.dir;
      if (s.state === 'carried') {
        x = k.x - Math.cos(k.dir) * 0.15 - Math.sin(k.dir) * 0.35; z = k.y - Math.sin(k.dir) * 0.15 + Math.cos(k.dir) * 0.35; y = 0.75; rot = Math.PI / 2 - k.dir;
      }
      if (s.state === 'hooked') { z = s.y + 0.14; rot = 0; }
      const t = Math.min(1, dt * 14);
      o.position.x += (x - o.position.x) * t; o.position.y += (y - o.position.y) * Math.min(1, dt * 5); o.position.z += (z - o.position.z) * t;
      o.rotation.y = lerpAngle(o.rotation.y, rot, Math.min(1, dt * 12));
      animate(r, poseOf(s), s.speed, dt, time + i * 1.7, s.vault > 0 ? 1 - s.vault / 0.8 : 0);
    });
    let pose = k.carry ? 'carry' : 'idle', prog = 0;
    if (k.swing > 0) { pose = 'attack'; prog = 1 - k.swing / 0.4; } else if (k.stun > 0) pose = 'stun';
    else if (k.action) pose = k.action.type === 'break' || k.action.type === 'kick' ? 'break' : k.action.type === 'hook' ? 'reach' : 'repair';
    kRig.root.position.x += (k.x - kRig.root.position.x) * Math.min(1, dt * 14);
    kRig.root.position.z += (k.y - kRig.root.position.z) * Math.min(1, dt * 14);
    kRig.root.rotation.y = lerpAngle(kRig.root.rotation.y, Math.PI / 2 - k.dir, Math.min(1, dt * 12));
    animate(kRig, pose, k.speed, dt, time, prog);
    redStain.position.set(k.x + Math.cos(k.dir) * 1.2, 0.15, k.y + Math.sin(k.dir) * 1.2);
    redStain.visible = role !== 'killer' && k.wait <= 0;
    marks.forEach((m, i) => {
      const mk = role === 'killer' ? game.marks[game.marks.length - 1 - i] : null;
      m.material.opacity = mk ? Math.min(0.8, mk.t / 3) : 0;
      if (mk) m.position.set(mk.x, 0.12, mk.y);
    });
  }

  function cameraStep(dt, time) {
    const e = focusEntity(), k = game.killer;
    if (cine) {
      cine.t += dt;
      const q = Math.min(1, cine.t / cine.dur), ease = q * q * (3 - 2 * q);
      if (cine.type === 'intro') {
        const a = -0.6 + ease * 1.3;
        const from = tmp.set(26 + Math.sin(a) * 30, 17 - ease * 9, 20 + Math.cos(a) * 26);
        camera.position.lerpVectors(from, new THREE.Vector3(e.x - Math.cos(cam.yaw) * 4, 2.6, e.y - Math.sin(cam.yaw) * 4), Math.max(0, q - 0.65) / 0.35);
        camera.lookAt(26 + (e.x - 26) * ease, 1.2, 20 + (e.y - 20) * ease);
      } else {
        const h = cine.hook, a = 0.9 + ease * 1.4;
        camera.position.set(h.x + Math.cos(a) * (3.6 - ease), 1.2 + ease * 1.2, h.y + Math.abs(Math.sin(a)) * (3.6 - ease));
        camera.lookAt(h.x, 1.7, h.y);
        const i = cine.victim.id;
        // жертву поднимают с плеча на крюк
        if (cine.t < 0.9) { const u = cine.t / 0.9; sRigs[i].root.position.y = 0.75 * u - (1 - u) * 0.2; }
      }
      if (q >= 1) { cine = null; camPos.copy(camera.position); }
      return;
    }
    const tall = role === 'killer' ? 2.25 : e.crouch || e.state === 'downed' ? 0.9 : 1.55;
    target.lerp(tmp.set(e.x, tall, e.y), Math.min(1, dt * 14));
    const want = (role === 'killer' ? 3.2 : 3.9) + cam.pitch;
    const bx = -Math.cos(cam.yaw) * Math.cos(cam.pitch), bz = -Math.sin(cam.yaw) * Math.cos(cam.pitch), by = Math.sin(cam.pitch);
    // камера не проходит сквозь стены
    let d = want;
    for (let s = 0.3; s <= want; s += 0.2) {
      const x = Math.floor(target.x + bx * s), z = Math.floor(target.z + bz * s), h = target.y + by * s;
      const v = game.grid.inside(x, z) ? game.grid.solid[z * game.grid.W + x] : 1;
      if ((v === 1 || v === 2 || v === 3) && h < 3.5) { d = Math.max(0.7, s - 0.35); break; }
    }
    cam.dist += (d - cam.dist) * Math.min(1, dt * (d < cam.dist ? 25 : 4));
    cam.shake = Math.max(0, cam.shake - dt);
    const sh = settings.shake ? cam.shake * 0.25 : 0;
    camera.position.set(target.x + bx * cam.dist + Math.sin(time * 47) * sh, Math.min(5, target.y + by * cam.dist) + Math.sin(time * 61) * sh, target.z + bz * cam.dist + Math.cos(time * 53) * sh);
    camera.lookAt(target.x + Math.cos(cam.yaw) * 1.2, target.y + 0.05, target.z + Math.sin(cam.yaw) * 1.2);
    // сблизи не загораживаем обзор собственным героем
    const own = role === 'killer' ? kRig : sRigs[e.id];
    if (own && cam.dist < 1.1) own.root.visible = false; else if (own && role === 'killer') own.root.visible = true;
  }

  function ambience(dt) {
    const e = focusEntity(), k = game.killer;
    if (role !== 'killer') {
      const d = dist(e, k), level = k.wait > 0 ? 0 : Math.max(0, 1 - (d - 3) / 17);
      hud.terror = level;
      hud.heart -= dt;
      if (level > 0.05 && hud.heart <= 0) { sfx.heartbeat(0.25 + level * 0.75); hud.heart = 1.25 - level * 0.75; }
    } else hud.terror = 0;
    hud.stepT -= dt;
    if (e.speed > 1.5 && hud.stepT <= 0) { sfx.step(e.speed > 3 ? 1 : 0.45); hud.stepT = e.speed > 3 ? 0.3 : 0.48; }
    hud.genT -= dt;
    if (hud.genT <= 0) {
      const g = game.gens.filter((x) => x.done || x.workers).sort((a, b) => dist(a, e) - dist(b, e))[0];
      if (g && dist(g, e) < 14) sfx.generator((1 - dist(g, e) / 14) * (g.done ? 0.7 : 1.3));
      hud.genT = 0.18;
    }
    hud.nextLightning -= dt;
    if (hud.nextLightning <= 0) { hud.lightning = 1; hud.nextLightning = 11 + Math.random() * 18; sfx.thunder(); }
    hud.lightning = Math.max(0, hud.lightning - dt * 2.6);
    hud.hurt = Math.max(0, hud.hurt - dt * 1.4);
  }

  return {
    game, scene, camera, role, hud, me, focusEntity, cam,
    get cine() { return cine; },
    skip() { if (cine && cine.t > 0.4) { camPos.copy(camera.position); cine = null; } },
    nextSpectate() { spectate++; },
    update(dt, time, input) {
      if (hud.paused) return;
      if (cine && (input.taps.action || input.taps.attack)) this.skip();
      // во время кат-сцены матч стоит
      if (!cine && !hud.finished) {
        applyInput(input);
        let left = dt;
        while (left > 1e-4) { const h = Math.min(left, 1 / 40); bots.step(h); game.step(h); left -= h; }
        const p = me();
        if (role !== 'killer' && p.input.skill && !p.skill && p.state !== 'carried') p.input.skill = false;
      }
      handleEvents();
      const p = me();
      const out = role !== 'killer' && (p.state === 'dead' || p.state === 'escaped');
      if ((game.over || (out && !hud.watch)) && !hud.finished) {
        hud.endT += dt;
        if (hud.endT > 2.2) this.finish();
      }
      updateModels(dt, time);
      world.update(dt, time);
      cameraStep(dt, time);
      // на облёте туман реже, чтобы было видно усадьбу
      scene.fog.density = cine?.type === 'intro' ? 0.01 : 0.028;
      ambience(dt);
      for (const s of lightSources) if (s.gen) s.k = s.gen.done ? 1.1 : s.gen.workers ? 0.4 : 0;
      const e = focusEntity();
      pool.update(lightSources, tmp.set(e.x, 1.5, e.y), time);
      moon.position.set(e.x - 9, 20, e.y + 7); moon.target.position.set(e.x, 0, e.y);
      const flash = hud.lightning > 0 ? (Math.sin(hud.lightning * 40) > -0.3 ? hud.lightning : 0) : 0;
      moon.intensity = 1.8 + flash * 5; hemi.intensity = 1.9 + flash * 1.8;
      scene.background.copy(fogColor).lerp(tmpColor.set(0x6c7ea8), flash * 0.6);
      lantern.position.set(e.x, 2.6, e.y);
      lantern.color.setHex(role === 'killer' ? 0xff6050 : 0xbfd0ff);
      rain.material.uniforms.time.value = time; rain.material.uniforms.center.value.copy(camera.position);
    },
    // подсказки над объектами: крюки с товарищами, ворота, генераторы для маньяка
    markers() {
      const out = [], p = me(), e = focusEntity();
      const add = (x, y, z, label, kind) => {
        tmp.set(x, y, z).project(camera);
        let sx = tmp.x, sy = tmp.y;
        if (tmp.z > 1) { sx = -sx; sy = -1; }
        out.push({ x: ((Math.max(-0.9, Math.min(0.9, sx)) + 1) / 2) * innerWidth, y: ((1 - Math.max(-0.8, Math.min(0.8, sy))) / 2) * innerHeight, label, kind });
      };
      if (cine) return out;
      if (role === 'killer') {
        if (p.perks.includes('hearing')) for (const g of game.gens) if (g.workers && !g.done) add(g.x, 2, g.y, '⚙', 'bad');
        if (p.carry) { const h = game.near(game.hooks, p, 99, (o) => !o.who); if (h) add(h.x, 2.8, h.y, `Крюк ${Math.round(dist(p, h))} м`, 'bad'); }
      } else {
        for (const s of game.survivors) if (s !== e && (s.state === 'hooked' || s.state === 'downed')) add(s.x, 2.4, s.y, `${s.name} ${Math.round(dist(e, s))} м`, s.state === 'hooked' ? 'bad' : 'warn');
        if (game.gensDone >= NEED_GENS) for (const g of game.gates) add(g.x, 3.6, g.y, `Ворота ${Math.round(dist(e, g))} м`, 'good');
        else { const g = game.near(game.gens, e, 99, (o) => !o.done); if (g) add(g.x, 3.1, g.y, `⚙ ${Math.round(dist(e, g))} м`, ''); }
      }
      return out;
    },
    finish() {
      if (hud.finished) return;
      const p = me(), over = game.over;
      const won = role === 'killer' ? over?.winner === 'killer' : p.state === 'escaped';
      const title = role === 'killer'
        ? (over.winner === 'killer' ? 'Усадьба забрала всех' : over.winner === 'draw' ? 'Ничья' : 'Они ушли от тебя')
        : (p.state === 'escaped' ? 'Ты дожил до рассвета' : 'Ночь победила');
      const score = Math.round(p.score + (won ? 1200 : 300));
      const before = levelOf(profile.xp);
      hud.finished = { title, won, score, rows: game.survivors.map((s) => ({ name: s.name, state: s.state, me: s === p })), gens: game.gensDone, before };
    },
    dispose() {
      setRain(false);
      const shared = new Set(Object.values(M).flat());
      scene.traverse((o) => {
        if (o.geometry && !o.isSprite) o.geometry.dispose();
        const m = o.material;
        if (m && !shared.has(m) && (o.isSprite || o.userData.own || m.isShaderMaterial)) m.dispose();
      });
      glow.dispose(); moon.shadow.map?.dispose();
    },
  };
}
const tmpColor = new THREE.Color();

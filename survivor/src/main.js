import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { PRESETS, PRESET_ORDER } from './config.js';
import { Post } from './post.js';
import { Environment } from './environment.js';
import { Character } from './character.js';
import { Input, Controller } from './controller.js';
import { CameraRig, MODES } from './camera.js';
import { setHairHashed } from './materials.js';

const params = new URLSearchParams(location.search);
const qa = params.has('anim') || params.has('cam');
const assets = (params.get('assets') || './assets').replace(/\/?$/, '/');
const $ = (id) => document.getElementById(id);
const warnings = [];
const warn = (msg, e) => { warnings.push(msg); console.info('[survivor] ' + msg, e?.message || ''); };

async function boot() {
  const canvas = $('view');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance', stencil: false });
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  if (!renderer.extensions.has('EXT_color_buffer_float')) throw new Error('This browser cannot render HDR targets (EXT_color_buffer_float).');

  const scene = new THREE.Scene();
  const loader = new GLTFLoader();
  const env = new Environment(renderer, scene);
  const character = new Character();
  await env.load(loader, assets, warn);
  await character.load(loader, assets, renderer, warn);
  scene.add(character.root);

  const input = new Input(canvas);
  const controller = new Controller(character, env, input);
  const rig = new CameraRig(env, character, controller, input);
  const post = new Post(renderer);
  controller.onLand = () => { rig.jolt = 1; };

  const coarse = matchMedia('(pointer: coarse)').matches;
  let quality = PRESETS[params.get('quality')] ? params.get('quality') : coarse ? 'medium' : 'high';
  let renderScale = 1;
  const drs = params.get('drs') !== '0' && !qa;
  const stats = { fps: 0, frameMs: 16.7 };

  function resize() {
    const p = PRESETS[quality];
    const pr = Math.min(devicePixelRatio || 1, p.maxPixelRatio);
    renderer.setPixelRatio(pr);
    renderer.setSize(innerWidth, innerHeight, false);
    post.setSize(innerWidth * pr * renderScale, innerHeight * pr * renderScale, p);
    rig.camera.aspect = innerWidth / innerHeight;
    rig.camera.updateProjectionMatrix();
    post.hasPrev = false;
  }
  function setQuality(q) {
    quality = q;
    env.setShadowSize(Math.min(PRESETS[q].shadow, renderer.capabilities.maxTextureSize));
    setHairHashed(character.materials, PRESETS[q].samples === 0);
    post.width = 0;
    resize();
  }
  setQuality(quality);
  addEventListener('resize', resize);

  let time = 0, slow = 0, fast = 0;
  const clockStart = Date.now();

  function hud() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    const el = Math.floor((qa ? 0 : Date.now() - clockStart) / 1000);
    $('stamp').textContent = '';
    $('stamp').append(qa ? '2031-10-14  17:42:08' : `2031-10-14  ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`,
      document.createElement('br'), `UNIT 07 · BODYCAM  ${p(Math.floor(el / 60))}:${p(el % 60)}`);
    const n = controller.nearest;
    $('prompt').textContent = n ? `[E] ${n.prompt || (n.type === 'door' ? 'Open' : 'Pick up')}` : '';
  }

  function render(dt, instant = false) {
    env.updateSun(rig.focus.clone().add(new THREE.Vector3(0, 0.9, 0)));
    post.mFinal.uniforms.grain.value = instant ? 0.015 : 0.035;
    post.mFinal.uniforms.distortion.value = rig.mode === 'fp' ? 0.11 : rig.mode === 'follow' ? 0.055 : 0.012;
    post.render(scene, rig.camera, { dt, time, exposure: env.exposure, instant });
  }

  /** Advance the simulation by dt seconds (no rendering). */
  function step(dt) {
    time += dt;
    if (input.pressed.has('KeyV')) { rig.cycle(); post.hasPrev = false; }
    if (input.pressed.has('KeyP')) setQuality(PRESET_ORDER[(PRESET_ORDER.indexOf(quality) + 1) % 4]);
    controller.update(dt, rig.mode);
    if (!controller.action) character.lookTarget = rig.lookTarget();
    character.update(dt, controller.state, env);
    rig.update(dt);
    input.pressed.clear();
  }

  let last = performance.now();
  let paused = false;
  function frame(now) {
    const raw = (now - last) / 1000;
    last = now;
    requestAnimationFrame(frame);
    if (paused || document.hidden) return;
    const dt = Math.min(raw, 1 / 20);
    step(dt);
    render(dt);
    hud();
    stats.frameMs += (raw * 1000 - stats.frameMs) * 0.05;
    stats.fps = 1000 / stats.frameMs;
    // dynamic resolution with hysteresis
    if (drs && raw < 0.25) {
      slow = stats.frameMs > 19.5 ? slow + raw : 0;
      fast = stats.frameMs < 17.2 ? fast + raw : 0;
      if (slow > 0.8 && renderScale > 0.55) { renderScale = Math.max(0.55, renderScale - 0.1); slow = 0; resize(); }
      if (fast > 4 && renderScale < 1) { renderScale = Math.min(1, renderScale + 0.1); fast = 0; resize(); }
    }
  }

  const app = {
    THREE, renderer, scene, env, character, controller, input, rig, post, warnings, stats,
    get quality() { return quality; },
    get renderScale() { return renderScale; },
    get state() {
      return {
        pos: controller.pos.toArray(), yaw: controller.yaw, speed: Math.hypot(controller.vel.x, controller.vel.z),
        airborne: controller.airborne, crouch: controller.crouch, camera: rig.mode, weights: { ...character.weights },
        clip: character.oneShot?.name ?? null, nearest: controller.nearest?.id ?? null, action: controller.action?.item.id ?? null,
        fps: stats.fps, quality, renderScale, phase: character.phase,
      };
    },
    setQuality,
    setPaused(v) { paused = v; },
    step(dt = 1 / 60, n = 1) { for (let i = 0; i < n; i++) step(dt); },
    render(dt = 1 / 60) { post.hasPrev = false; render(dt); hud(); },
    teleport(x, z, yaw = controller.yaw) {
      controller.pos.set(x, env.groundAt(x, z, 0.3), z);
      controller.yaw = input.yaw = yaw;
      character.root.rotation.y = yaw;
      controller.vel.set(0, 0, 0);
      rig.ready = false;
    },
  };
  window.__app = app;

  if (qa) {
    $('help').style.display = 'none';
    const anim = params.get('anim') || 'idle';
    const t = Number(params.get('t') || 0);
    const cam = params.get('cam') || 'follow';
    rig.setMode([...MODES, 'front', 'face', 'side'].includes(cam) ? cam : 'follow');
    if (params.has('yaw')) input.yaw += Number(params.get('yaw'));
    if (params.has('zoom')) input.zoom = Number(params.get('zoom'));
    if (params.has('pitch')) input.pitch = Number(params.get('pitch'));
    character.root.updateMatrixWorld(true);
    character.pose(anim, t);
    if (params.get('proc') !== '0') {
      // run the procedural layers on the frozen clip so IK and springs settle
      const s = controller.state;
      character.time = 0.5; character.blink.next = 99;
      for (let i = 0; i < 90; i++) {
        character.pose(anim, t);
        character.procedural(1 / 60, s, env);
      }
    }
    rig.update(0, true);
    env.setShadowSize(Math.min(PRESETS[quality].shadow, renderer.capabilities.maxTextureSize));
    await renderer.compileAsync(scene, rig.camera);
    render(1 / 60, true);
    render(1 / 60, true);
    hud();
    $('loading').remove();
    window.__ready = true;
  } else {
    rig.update(0);
    await renderer.compileAsync(scene, rig.camera);
    $('loading').remove();
    requestAnimationFrame((t) => { last = t; frame(t); });
    window.__ready = true;
  }
}

boot().catch((e) => {
  console.error(e);
  $('loading').textContent = 'Failed to start: ' + e.message;
  window.__error = String(e.stack || e);
});

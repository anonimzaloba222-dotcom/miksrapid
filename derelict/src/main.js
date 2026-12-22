import { loadSettings, clearSettings, assetLimits, initSettings } from './settings.js';
// Boot, main loop, overlay, HDR output, device presets and QA hooks.
import { loadAssets } from './assets.js';
import { Renderer, QUALITY, LAYER_ORDER } from './renderer.js';
import { Player } from './player.js';
import { bindInput, lock, enterFullscreen } from './input.js';
import { Sound } from './audio.js';
import { loadCharacter } from './character.js';
import { makeThirdPerson } from './thirdperson.js';
import { buildSurfaceMap } from './surfaces.js';

const $ = id => document.getElementById(id);
const canvas = $('c');
const params = new URLSearchParams(location.search);
const qa = params.has('shot') || params.has('cam');
const isTouch = params.get('touch') === '1' || (params.get('touch') !== '0' && (matchMedia('(pointer: coarse)').matches || /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)));
document.body.classList.toggle('touch', isTouch);
document.body.classList.toggle('qa', qa);
window.__ready = false;

function fail(e) {
  console.error(e);
  $('err').textContent = String(e.message || e);
  $('status').textContent = 'failed to start';
  window.__error = String(e.message || e);
}

function setupOutput(gl) {
  const out = { hdr: false, peak: 1, exposureBias: +(params.get('exposure') || 1), label: 'SDR' };
  const force = params.get('hdr');
  if (force === '0' || (force !== '1' && !matchMedia('(dynamic-range: high)').matches)) return out;
  if (!gl.drawingBufferStorage) return out;
  try {
    if (canvas.configureHighDynamicRange) canvas.configureHighDynamicRange({ mode: 'extended' });
    else if (gl.drawingBufferToneMapping) gl.drawingBufferToneMapping({ mode: 'extended' });
    else return out;
    gl.drawingBufferStorage(gl.RGBA16F, canvas.width, canvas.height);
    if (gl.getError() !== gl.NO_ERROR) return out;
    Object.assign(out, { hdr: true, peak: +(params.get('peak') || 2.8), label: 'HDR extended' });
  } catch (e) {
    console.info('HDR output unavailable:', e.message);
  }
  return out;
}

async function boot() {
  const gl = canvas.getContext('webgl2', { antialias: false, alpha: false, depth: false, stencil: false, powerPreference: 'high-performance' });
  if (!gl) throw new Error('WebGL2 is required');
  if (!gl.getExtension('EXT_color_buffer_float')) throw new Error('EXT_color_buffer_float is required');
  gl.getExtension('OES_texture_float_linear');
  canvas.addEventListener('webglcontextlost', e => {
    e.preventDefault();
    clearSettings();   // never keep settings that may have caused the loss
    // out of graphics memory on a phone: retry once with the light preset
    if (isTouch && !params.has('quality') && !sessionStorage.getItem('derelict-safe')) {
      sessionStorage.setItem('derelict-safe', '1');
      location.reload();
      return;
    }
    $('start').style.display = 'flex'; $('start').classList.remove('hidden');
    fail(new Error('graphics context lost, reload the page (try ?quality=low)'));
  });

  const dbg = gl.getExtension('WEBGL_debug_renderer_info');
  const gpu = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : '';
  const software = /swiftshader|llvmpipe|software/i.test(gpu);
  // budget graphics chips and phones with little memory start on the light preset
  const weak = /Mali-(4|T|G31|G51|G52|G57|G68|G71|G72)|Adreno \(TM\) ([345]\d\d|6[01]\d)|PowerVR/i.test(gpu) || (navigator.deviceMemory || 8) <= 4;
  let quality = QUALITY[params.get('quality')] ? params.get('quality') : isTouch ? 'low' : software ? 'medium' : 'high';

  const gfx = loadSettings();
  const base = params.get('assets') || 'assets/';
  // phones with little memory keep the screen resolution but load half-size textures and lightmap
  const limits = quality === 'phone' && (navigator.deviceMemory || 8) <= 4
    ? { ...QUALITY.phone, texSize: 512, lightmapSize: 2048, decalSize: 2048 } : QUALITY[quality];
  $('status').textContent = 'loading scene…';
  const assets = await loadAssets(gl, base, f => { $('bar').firstElementChild.style.width = `${f * 85}%`; }, assetLimits(gfx, limits));
  $('status').textContent = 'filtering reflections, casting sun shadows…';
  await new Promise(r => setTimeout(r, 30));
  const renderer = new Renderer(gl, assets, quality);
  renderer.debug = +(params.get('debug') || 0);
  if (params.has('fog')) renderer.density = +params.get('fog');
  $('bar').firstElementChild.style.width = '100%';

  const M = assets.manifest;
  const surfaceAt = buildSurfaceMap(assets.meshes, M.materials || LAYER_ORDER);
  for (const m of Object.values(assets.meshes)) m.data = null;

  const sound = new Sound();
  const player = new Player(M.colliders, M.spawn, (p, force) => sound.footstep(surfaceAt(p[0], p[1], p[2]), force));
  const out = setupOutput(gl);

  $('status').textContent = 'loading survivor…';
  let character = null;
  try {
    character = await loadCharacter(gl, base + 'char/', isTouch ? 1024 : 2048);
  } catch (e) { console.error('character:', e); }
  renderer.character = character;
  const thirdPerson = makeThirdPerson(player);
  let third = (params.get('view') || localStorage.getItem('derelict-view') || 'third') !== 'first';

  let bodycam = params.get('bodycam') !== '0';
  let hudOn = params.get('hud') !== '0';
  let started = false, paused = true;
  const fixedScale = params.has('scale') ? +params.get('scale') : null;
  if (fixedScale) renderer.scale = fixedScale;

  // fixed view for QA
  let view = null;
  if (params.has('cam')) {
    const [x, y, z, yaw = 0, pitch = 0] = params.get('cam').split(',').map(Number);
    view = { pos: [x, y, z], yaw, pitch };
  } else if (params.has('shot')) {
    const s = params.get('shot');
    const shot = M.shots.find(v => v.name === s) || M.shots[+s];
    if (!shot) throw new Error(`no shot "${s}"; have ${M.shots.map(v => v.name).join(', ')}`);
    view = { pos: shot.pos, yaw: shot.yaw, pitch: shot.pitch };
  }

  const resize = () => {
    // cap the backing store per preset
    const dpr = Math.min(devicePixelRatio || 1, renderer.quality.dpr);
    let w = Math.max(2, Math.round(canvas.clientWidth * dpr)), h = Math.max(2, Math.round(canvas.clientHeight * dpr));
    if (isTouch) {
      // shade only as many pixels as the scene is rendered at, instead of running the camera pass full size
      const Q = renderer.quality;
      const k = renderer.scale * Q.maxScale * Math.min(1, Math.sqrt(Q.maxPixels / (w * h)));
      w = Math.max(64, Math.round(w * k / 2) * 2); h = Math.max(64, Math.round(h * k / 2) * 2);
      renderer.direct = true;
    }
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w; canvas.height = h;
      if (out.hdr) gl.drawingBufferStorage(gl.RGBA16F, w, h);
    }
    renderer.resize(w, h);
  };

  let msgTimer = 0;
  const toast = text => {
    $('msg').textContent = text; $('msg').style.opacity = 1;
    clearTimeout(msgTimer);
    msgTimer = setTimeout(() => { $('msg').style.opacity = 0; }, 1800);
  };

  const showOverlays = () => {
    $('hud').style.display = hudOn ? 'block' : 'none';
    $('touch').style.display = isTouch && !paused && (!view || params.get('touch') === '1') ? 'block' : 'none';
  };
  const setPaused = p => {
    paused = p;
    $('start').classList.toggle('hidden', !p);
    $('start').classList.toggle('paused', started && p);
    if (p) { $('go').textContent = started ? 'RESUME' : 'ENTER'; $('status').textContent = started ? 'paused' : 'ready'; }
    showOverlays();
  };
  const enter = () => {
    started = true;
    sound.start();
    if (isTouch) enterFullscreen(); else lock(canvas);
    setPaused(false);
  };
  const onKey = code => {
    if (code === 'KeyB') { bodycam = !bodycam; renderer.reset = true; toast(`body cam effect ${bodycam ? 'on' : 'off'}`); }
    if (code === 'KeyQ') {
      const names = ['low', 'phone', 'medium', 'high'];
      quality = names[(names.indexOf(renderer.quality.name) + 1) % names.length];
      renderer.scale = fixedScale || 1;
      renderer.setQuality(quality);
      toast(`quality ${quality}`);
    }
    if (code === 'Space' && !paused) player.jump();
    if (code === 'KeyV' && character) {
      third = !third; renderer.reset = true;
      try { localStorage.setItem('derelict-view', third ? 'third' : 'first'); } catch { /* storage disabled */ }
      toast(third ? 'third person' : 'first person');
    }
    if (code === 'KeyF') { player.torch = !player.torch; sound.ctx && sound.burst({ dur: 0.015, f: 3500, q: 6, gain: 0.2 }); }
    if (code === 'KeyM') { sound.setMuted(!sound.muted); toast(sound.muted ? 'sound off' : 'sound on'); }
    if (code === 'KeyH') { hudOn = !hudOn; showOverlays(); }
    if (code === 'KeyR' && started) { player.reset(); renderer.reset = true; }
    if (code === 'Enter' && paused && !$('go').disabled) enter();
    if (code === 'Pause' && started) setPaused(true);
  };
  $('go').addEventListener('click', enter);
  bindInput({
    canvas, player, onKey, isTouch,
    onLockChange: locked => { if (started && !isTouch) setPaused(!locked); },
    onTouchStart: () => sound.start(),
  });
  document.addEventListener('visibilitychange', () => {
    if (!sound.ctx) return;
    if (document.hidden) sound.ctx.suspend(); else sound.ctx.resume();
  });

  const t0 = Date.UTC(2026, 9, 14, 17, 41, 8);
  let recorded = 0, stampSec = -1;
  const hud = (dt, fps) => {
    recorded += Math.max(0, dt);
    const sec = Math.floor(recorded);
    if (sec === stampSec) return;
    stampSec = sec;
    const d = new Date(t0 + sec * 1000).toISOString();
    $('stamp').textContent = `${d.slice(0, 10)}  ${d.slice(11, 19)} -0400`;
    $('dur').textContent = [sec / 3600, sec / 60 % 60, sec % 60].map(v => String(Math.floor(v)).padStart(2, '0')).join(':');
    $('info').textContent = `${out.label} · ${renderer.quality.name} · ${renderer.width}×${renderer.height} · ${gpu.slice(0, 40)}${fps && !view ? ` · ${fps.toFixed(0)} fps` : ''}`;
  };

  $('go').disabled = false;
  if (view) { $('start').style.display = 'none'; paused = false; showOverlays(); } else setPaused(true);
  resize();

  // fixed QA views show the survivor only when placed with ?char=x,y,z,yaw
  if (character && view && params.has('char')) {
    const [x, y, z, yaw = 0] = params.get('char').split(',').map(Number);
    Object.assign(player, { pos: [x, y, z], smoothY: y, yaw, grounded: true });
    character.yaw = yaw;
    for (let i = 0; i < 40; i++) character.update(1 / 30, player, false);
  } else if (view) renderer.character = null;
  const settle = +(params.get('frames') || 24);
  let fpsCap = 60, ceiling = 1, nextAt = 0, last = performance.now(), frameMs = 16.7, adaptAt = 0, shown = 0, elapsed = 0, titleFrames = 0;
  window.__app = { renderer, player, assets, out, gpu, toast, character };

  let autoRes = true;
  const bias = out.exposureBias;
  const countFrame = initSettings(gfx, quality, (v, name) => {
    autoRes = v.autoRes;
    fpsCap = v.fps; ceiling = 1; renderer.scale = fixedScale || 1; frameMs = 1000 / (v.fps || 60);
    if (name !== renderer.quality.name || name === 'custom') renderer.setQuality(name);
    renderer.density = v.shafts === 0 ? 0 : 0.018;
    out.exposureBias = bias + v.bright;
    bodycam = v.bodycam;
    renderer.reset = true;
  });

  const frame = now => {
    // phones: no more than 60 frames a second, whatever the screen refreshes at
    if (isTouch && !view && fpsCap) {
      if (now < nextAt - 3) { requestAnimationFrame(frame); return; }
      nextAt = Math.max(nextAt + 1000 / fpsCap, now);
    }
    const raw = Math.min(250, now - last);
    last = now;
    const dt = Math.min(0.05, raw / 1000) || 0.016;
    resize();
    // the title and pause screens are nearly opaque: a handful of frames is enough there
    if (!view && paused && ++titleFrames > 30 && !renderer.reset) { requestAnimationFrame(frame); return; }
    if (!paused) titleFrames = 0;
    let cam;
    if (view) {
      cam = { ...view, roll: 0, skew: 0, shutter: 0, instantExposure: true };
    } else {
      if (!paused) player.update(dt);
      cam = player.camera(bodycam);
      if (character) {
        character.update(paused ? 0 : dt, player, !third);
        player.stride = character.stride;
        cam.bodycam = bodycam;
        if (third) cam = thirdPerson(cam, dt);
        else cam.firstPerson = true;
        // backed into a corner the camera sits inside the head: drop it
        if (cam.tooClose) cam.firstPerson = true;
      }
    }
    elapsed += dt;
    cam.bodycam = bodycam;
    cam.torch = player.torch || params.get('torch') === '1' ? 14 : 0;
    cam.fade = view ? 1 : Math.min(1, elapsed / 1.2);
    renderer.render(cam, view ? 1 / 60 : dt, out);
    countFrame(now);
    shown++;
    if (!view && !paused) sound.update(elapsed, { exertion: player.exertion, breathPhase: player.breath, yaw: player.camYaw, turnRate: player.yawRate });
    if (!paused) hud(dt, 1000 / frameMs); else if (stampSec < 0) hud(0);

    // adaptive resolution, aiming at 60 fps. A level that proved too slow is not tried again, so the rate
    // does not swing; a phone that cannot hold 60 even at the floor is locked to an even 30 instead.
    if (autoRes && !view && !fixedScale && !software && !paused && shown > 30) {
      frameMs += (raw - frameMs) * 0.05;
      if (now > adaptAt) {
        const min = renderer.quality.minScale, budget = 1000 / (fpsCap || 60);
        if (frameMs > budget * 1.17 && renderer.scale > min) {
          renderer.scale = Math.max(min, renderer.scale - 0.08); ceiling = renderer.scale; adaptAt = now + 1200;
        } else if (isTouch && fpsCap === 60 && frameMs > 24) {
          fpsCap = 30; frameMs = 33.3; adaptAt = now + 4000;
        } else if (frameMs < budget * 1.03 && renderer.scale < ceiling) {
          renderer.scale = Math.min(ceiling, renderer.scale + 0.05); adaptAt = now + 5000;
        }
      }
    }
    if (view && shown >= settle) {
      gl.finish();
      const err = gl.getError();
      if (err) console.error('GL error 0x' + err.toString(16));
      window.__ready = true;
      return; // hold the last frame: screenshots stay stable and cheap
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

boot().catch(e => { $('start').style.display = 'flex'; fail(e); });

// Точка входа: рендер, цикл, меню и HUD.
import * as THREE from 'three';
import { loadTextures, makeMaterials } from './render/world.js';
import { makeEnvironment, QUALITY } from './render/effects.js';
import { createLobby } from './lobby.js';
import { createMatch } from './match.js';
import { Controls } from './ui/controls.js';
import { SURVIVORS, KILLERS, PERKS, defaultProfile, applyReward, buy, levelOf, perkSlots } from './sim/data.js';
import { NEED_GENS } from './sim/game.js';
import { sfx, unlockAudio, setVolume, suspendAudio } from './audio.js';

const $ = (s) => document.querySelector(s);
const probe = document.createElement('div');
probe.style.cssText = 'display:flex;flex-direction:column;row-gap:1px;position:absolute';
probe.append(document.createElement('div'), document.createElement('div'));
document.body.appendChild(probe);
if (probe.scrollHeight !== 1) document.documentElement.classList.add('no-gap');
probe.remove();
const load = (key, def) => { try { return { ...def, ...JSON.parse(localStorage.getItem(key) || '{}') }; } catch { return def; } };
const profile = load('cbd.profile', defaultProfile());
const cores = navigator.hardwareConcurrency || 4;
const settings = load('cbd.settings', { quality: cores >= 8 ? 'medium' : 'low', fps: 60, autoScale: true, volume: 0.8, sens: 1, runToggle: true, shake: true, showFps: false, hud: {} });
const save = () => { localStorage.setItem('cbd.profile', JSON.stringify(profile)); localStorage.setItem('cbd.settings', JSON.stringify(settings)); };

const canvas = $('#view');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: settings.quality !== 'low', powerPreference: 'high-performance' });
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.6;
let quality, materials, envMap, lobby, match = null, dyn = 1;
const controls = new Controls($('#touch'), settings, () => save());

function applyQuality() {
  quality = QUALITY[settings.quality] || QUALITY.medium;
  renderer.shadowMap.enabled = quality.shadow > 0;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  resize();
}
function resize() {
  const ratio = Math.min(devicePixelRatio || 1, 2) * quality.scale * dyn;
  renderer.setPixelRatio(ratio);
  renderer.setSize(innerWidth, innerHeight, false);
  for (const v of [lobby, match]) if (v) { v.camera.aspect = innerWidth / innerHeight; v.camera.updateProjectionMatrix(); }
}
addEventListener('resize', resize);

function buildLobby() {
  materials = makeMaterials(loadTextures(Math.min(8, renderer.capabilities.getMaxAnisotropy())), quality.level);
  lobby = createLobby(materials, envMap, quality);
  lobby.select(profile.role === 'killer' ? profile.killer : profile.survivor);
  resize();
}

// ---------- меню ----------
let tab = 'play';
function renderMenu() {
  const lvl = levelOf(profile.xp), slots = perkSlots(profile.xp);
  const chip = (on, attrs, text) => `<button class="chip${on ? ' on' : ''}" ${attrs}>${text}</button>`;
  const owned = (id) => profile.owned.includes(id);
  let body = '';
  if (tab === 'play') {
    const k = KILLERS.find((x) => x.id === profile.killer);
    const sv = SURVIVORS.find((x) => x.id === profile.survivor);
    body = `<div class="row">${chip(profile.role === 'survivor', 'data-role="survivor"', 'Выживший')}${chip(profile.role === 'killer', 'data-role="killer"', 'Маньяк')}</div>`;
    body += profile.role === 'survivor'
      ? `<div class="row">${SURVIVORS.map((c) => chip(c.id === profile.survivor, `data-surv="${c.id}"`, c.name)).join('')}</div><p><b>${sv.name}</b>, ${sv.role.toLowerCase()}. Почини ${NEED_GENS} генераторов, открой ворота и беги.</p>`
      : `<div class="row">${KILLERS.map((c) => chip(c.id === profile.killer, `data-killer="${c.id}"`, `${c.name}${owned(c.id) ? '' : ` · ${c.cost}✦`}`)).join('')}</div><p>${k.desc}</p>`;
    body += `<div class="row small">Боты: ${[['easy', 'Новички'], ['normal', 'Обычные'], ['hard', 'Опытные']].map(([id, n]) => chip(profile.difficulty === id, `data-diff="${id}"`, n)).join('')}</div>`;
    body += '<button class="primary" data-start>В УСАДЬБУ</button>';
  } else if (tab === 'perks') {
    const side = profile.role;
    body = `<p class="small">${side === 'killer' ? 'Перки маньяка' : 'Перки выжившего'}: выбрано ${profile.perks[side].length} из ${slots}${slots < 3 ? ' (третий слот с 4 уровня)' : ''}</p><div class="list">`
      + PERKS[side].map((p) => `<button class="perk${profile.perks[side].includes(p.id) ? ' on' : ''}" data-perk="${p.id}"><b>${p.name}</b><i>${owned(p.id) ? (profile.perks[side].includes(p.id) ? 'надет' : 'надеть') : `купить · ${p.cost}✦`}</i><span>${p.desc}</span></button>`).join('')
      + '</div>';
  } else if (tab === 'settings') {
    const opt = (key, values) => values.map(([v, n]) => chip(settings[key] === v, `data-set="${key}" data-val="${v}"`, n)).join('');
    body = `<div class="list">
      <div class="row small">Графика ${opt('quality', [['low', 'Низкая'], ['medium', 'Средняя'], ['high', 'Высокая']])}</div>
      <div class="row small">Кадры/с ${opt('fps', [[30, '30'], [60, '60'], [90, '90'], [120, '120']])}</div>
      <div class="row small">Авторазрешение ${opt('autoScale', [[true, 'Вкл'], [false, 'Выкл']])}</div>
      <div class="row small">Бег ${opt('runToggle', [[true, 'Переключатель'], [false, 'Удерживать']])}</div>
      <div class="row small">Тряска камеры ${opt('shake', [[true, 'Вкл'], [false, 'Выкл']])}</div>
      <div class="row small">Счётчик кадров ${opt('showFps', [[true, 'Вкл'], [false, 'Выкл']])}</div>
      <label class="row small">Громкость <input type="range" min="0" max="1" step="0.05" value="${settings.volume}" data-range="volume"></label>
      <label class="row small">Чувствительность обзора <input type="range" min="0.4" max="2.2" step="0.1" value="${settings.sens}" data-range="sens"></label>
      <div class="row"><button class="chip" data-edit-hud>Настроить кнопки</button></div></div>`;
  } else {
    body = `<div class="list small"><p><b>Движение:</b> левый палец. <b>Обзор:</b> правый палец по экрану.</p>
      <p><b>Действие</b> — удерживай (ремонт, лечение, ворота), касание — уронить доску или перелезть.</p>
      <p><b>Проверка реакции:</b> жми «Действие», когда черта в светлой части шкалы.</p>
      <p><b>В руках маньяка:</b> часто жми «Действие», чтобы вырваться.</p>
      <p><b>Маньяк:</b> ударь дважды, подними, отнеси на крюк. Третий крюк — смерть.</p>
      <p>Всего матчей: ${profile.matches}, побед: ${profile.wins}. Игра работает без интернета.</p>
      <p>Текстуры: Poly Haven (CC0). Движок: three.js (MIT).</p></div>`;
  }
  $('#menu').innerHTML = `<header><h1>Craft <em>by</em> Daylight</h1><div class="stats">ур. ${lvl} · ${profile.embers}✦</div></header>
    <nav>${[['play', 'Игра'], ['perks', 'Перки'], ['settings', 'Настройки'], ['help', 'Как играть']].map(([id, n]) => chip(tab === id, `data-tab="${id}"`, n)).join('')}</nav>
    <section>${body}</section>`;
}

$('#menu').addEventListener('click', (ev) => {
  const t = ev.target.closest('button');
  if (!t) return;
  unlockAudio(); sfx.click();
  const d = t.dataset;
  if (d.tab) tab = d.tab;
  if (d.role) { profile.role = d.role; lobby.select(d.role === 'killer' ? profile.killer : profile.survivor); }
  if (d.surv) { profile.survivor = d.surv; lobby.select(d.surv); }
  if (d.killer) pickKiller(d.killer);
  if (d.diff) profile.difficulty = d.diff;
  if (d.perk) togglePerk(d.perk);
  if (d.set) {
    settings[d.set] = d.val === 'true' ? true : d.val === 'false' ? false : Number.isNaN(Number(d.val)) ? d.val : Number(d.val);
    if (d.set === 'quality') { dyn = 1; applyQuality(); buildLobby(); }
    if (d.set === 'autoScale') { dyn = 1; resize(); }
  }
  if ('editHud' in d) { startHudEditor(); save(); return; }
  if ('start' in d) { startMatch(); return; }
  save(); renderMenu();
});
$('#menu').addEventListener('input', (ev) => {
  const key = ev.target.dataset.range;
  if (!key) return;
  settings[key] = Number(ev.target.value);
  if (key === 'volume') { unlockAudio(); setVolume(settings.volume); }
  save();
});
function pickKiller(id) {
  const k = KILLERS.find((x) => x.id === id);
  if (!profile.owned.includes(id) && !buy(profile, id, k.cost)) return;
  profile.killer = id; lobby.select(id);
}
function togglePerk(id) {
  const side = profile.role, list = profile.perks[side], p = PERKS[side].find((x) => x.id === id);
  if (!profile.owned.includes(id)) { buy(profile, id, p.cost); return; }
  if (list.includes(id)) list.splice(list.indexOf(id), 1);
  else { list.push(id); while (list.length > perkSlots(profile.xp)) list.shift(); }
}

// поворот камеры и выбор героя касанием в лобби
let drag = null;
canvas.addEventListener('pointerdown', (e) => { if (!match) { drag = { x: e.clientX, y: e.clientY, moved: 0 }; unlockAudio(); } });
canvas.addEventListener('pointermove', (e) => {
  if (!drag || match) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  drag.moved += Math.abs(dx) + Math.abs(dy); drag.x = e.clientX; drag.y = e.clientY;
  lobby.drag(dx, dy);
});
addEventListener('pointerup', (e) => {
  if (drag && !match && drag.moved < 8) {
    const id = lobby.pick(e.clientX, e.clientY);
    if (KILLERS.some((k) => k.id === id)) { profile.role = 'killer'; pickKiller(id); save(); renderMenu(); }
    else if (id) { profile.role = 'survivor'; profile.survivor = id; lobby.select(id); save(); renderMenu(); }
  }
  drag = null;
});

// ---------- редактор кнопок ----------
function startHudEditor() {
  document.body.className = 'editing';
  controls.editing = true; controls.setRole(profile.role); controls.selected = null;
  $('#editor').hidden = false;
}
$('#editor').addEventListener('click', (ev) => {
  const d = ev.target.closest('button')?.dataset;
  if (!d) return;
  if (d.size && controls.selected) {
    const c = controls.conf(controls.selected);
    settings.hud[controls.selected] = { ...c, s: Math.max(44, Math.min(180, c.s + Number(d.size))) };
  }
  if (d.opacity) settings.hud.opacity = Math.max(0.25, Math.min(1, (settings.hud.opacity ?? 0.75) + Number(d.opacity)));
  if (d.reset !== undefined) settings.hud = {};
  controls.layout(); save();
  if (d.done !== undefined) { controls.editing = false; $('#editor').hidden = true; document.body.className = 'lobby'; controls.el.textContent = ''; controls.buttons = {}; controls.stick = null; renderMenu(); }
});

// ---------- матч ----------
function startMatch() {
  match = createMatch(materials, envMap, quality, profile, settings, (Date.now() % 100000) + 1);
  controls.setRole(match.role);
  document.body.className = 'match';
  $('#result').hidden = true; $('#pause').hidden = true; $('#feed').textContent = '';
  hudCache = {};
  resize();
}
function endMatch() {
  match.dispose(); match = null; controls.reset();
  document.body.className = 'lobby';
  $('#result').hidden = true; $('#pause').hidden = true;
  renderMenu();
}
const STATE = { healthy: 'цел', injured: 'ранен', downed: 'на земле', carried: 'схвачен', hooked: 'на крюке', dead: 'погиб', escaped: 'спасён' };
function showResult(r) {
  applyReward(profile, r); save();
  const up = levelOf(profile.xp) > r.before;
  $('#result').innerHTML = `<div class="card"><h2 class="${r.won ? 'good' : 'bad'}">${r.title}</h2>
    <table>${r.rows.map((x) => `<tr class="${x.me ? 'me' : ''}"><td>${x.name}</td><td>${STATE[x.state]}</td></tr>`).join('')}</table>
    <p>Генераторы: ${r.gens}/${NEED_GENS} · Опыт +${r.score} · Угольки +${Math.round(r.score / 5) + (r.won ? 60 : 0)}✦${up ? ` · <b>Новый уровень ${levelOf(profile.xp)}!</b>` : ''}</p>
    <div class="row"><button class="primary" data-again>Ещё матч</button><button class="chip" data-lobby>К костру</button></div></div>`;
  $('#result').hidden = false;
  controls.reset();
}
$('#result').addEventListener('click', (ev) => {
  const d = ev.target.closest('button')?.dataset;
  if (!d) return;
  sfx.click();
  if ('again' in d) { match.dispose(); match = null; startMatch(); } else endMatch();
});
function setPaused(on) {
  if (!match || match.hud.finished) return;
  match.hud.paused = on; controls.reset(); $('#pause').hidden = !on;
}
$('#pausebtn').addEventListener('click', () => setPaused(true));
$('#pause').addEventListener('click', (ev) => {
  const d = ev.target.closest('button')?.dataset;
  if (!d) return;
  if ('resume' in d) setPaused(false);
  if ('quit' in d) endMatch();
});
$('#skip').addEventListener('click', () => match?.skip());
// кнопка «назад» на Android (вызывается из Java)
window.onBack = () => {
  if (controls.editing) { $('#editor [data-done]').click(); return true; }
  if (match) { if (match.hud.finished) endMatch(); else setPaused(!match.hud.paused); return true; }
  if (tab !== 'play') { tab = 'play'; renderMenu(); return true; }
  return false;
};
document.addEventListener('visibilitychange', () => { if (document.hidden) { setPaused(true); suspendAudio(); save(); } else unlockAudio(); });

// ---------- HUD ----------
let hudCache = {};
const put = (key, sel, value, prop = 'innerHTML') => { if (hudCache[key] !== value) { hudCache[key] = value; $(sel)[prop] = value; } };
function updateHud() {
  const g = match.game, h = match.hud, p = match.me(), e = match.focusEntity();
  const cine = !!match.cine;
  document.body.classList.toggle('cine', cine);
  put('obj', '#objective', g.collapse !== null ? `Ворота открыты: ${Math.ceil(g.collapse)} с` : g.gensDone >= NEED_GENS ? 'Открой ворота' : `⚙ ${NEED_GENS - g.gensDone}`);
  put('team', '#team', g.survivors.map((s) => {
    const bar = s.state === 'hooked' ? `<u style="width:${Math.max(0, (s.hookT / 120) * 100)}%"></u>` : '';
    return `<div class="s-${s.state}${s === p ? ' me' : ''}"><b>${s.name}</b><i>${STATE[s.state]}${s.hooks ? ` ${'†'.repeat(Math.min(3, s.hooks))}` : ''}</i>${bar}</div>`;
  }).join(''));

  let label = '', prog = -1, show = false, text = '';
  if (match.role === 'killer') {
    const k = g.killer, opt = g.killerOption(k);
    show = !!opt; label = opt?.label;
    controls.show('attack', !k.carry, k.cooldown > 0 ? '…' : 'Удар');
    if (k.action) { prog = k.action.t / k.action.need; text = k.action.label; }
    if (k.wait > 0) text = `Охота начнётся через ${Math.ceil(k.wait)}…`;
  } else {
    const opt = g.survivorOption(p);
    show = !!opt; label = opt?.label;
    if (p.state === 'carried') { show = true; label = 'Вырваться'; prog = p.wiggle; text = 'Жми, чтобы вырваться!'; }
    else if (p.action) { prog = p.action.type === 'unhook' ? p.action.t : p.action.t; text = p.action.label || 'Лечишься'; }
    else if (p.state === 'downed') { text = 'Ты ранен. Ползи к товарищу'; prog = p.healP || -1; }
    else if (p.state === 'hooked') { text = 'Ты на крюке. Жди помощи'; prog = p.hookT / 120; }
    else if (p.healP > 0) { prog = p.healP; text = 'Тебя лечат'; }
    controls.show('item', p.item?.type === 'medkit' && p.state === 'injured', 'Аптечка');
    controls.buttons.crouch?.classList.toggle('lock', h.crouch);
    controls.buttons.run?.classList.toggle('lock', !!h.runLock && settings.runToggle);
    if (e !== p) text = `Наблюдаешь: ${e.name}`;
  }
  controls.show('action', show, label);
  put('ptext', '#progress span', text || '', 'textContent');
  $('#progress').classList.toggle('on', !!text || prog >= 0);
  $('#progress i').style.width = `${Math.max(0, Math.min(1, prog)) * 100}%`;
  $('#progress b').style.visibility = prog >= 0 ? '' : 'hidden';

  const sk = match.role !== 'killer' && p.skill;
  $('#skill').hidden = !sk;
  if (sk) {
    const zone = $('#skill .zone');
    zone.style.left = `${sk.at * 100}%`; zone.style.width = `${sk.size * 100}%`;
    $('#skill .needle').style.left = `${Math.min(1, sk.t) * 100}%`;
  }
  $('#terror').style.opacity = (h.terror || 0) * 0.85 * (0.75 + 0.25 * Math.sin(performance.now() / (210 - (h.terror || 0) * 120)));
  $('#hurt').style.opacity = Math.max(h.hurt, p.state === 'downed' ? 0.55 : 0);
  $('#spectate').hidden = !(match.role !== 'killer' && h.watch);

  const layer = $('#markers'), list = match.markers();
  while (layer.children.length < list.length) layer.appendChild(document.createElement('div'));
  [...layer.children].forEach((el, i) => {
    const m = list[i];
    el.style.display = m ? '' : 'none';
    if (!m) return;
    if (el.textContent !== m.label) el.textContent = m.label;
    el.className = m.kind; el.style.transform = `translate(${m.x}px, ${m.y}px) translate(-50%, -50%)`;
  });

  while (h.messages.length) {
    const m = h.messages.shift(), el = document.createElement('div');
    el.textContent = m.text; el.className = m.kind; $('#feed').appendChild(el);
    setTimeout(() => el.remove(), 3500);
    while ($('#feed').children.length > 3) $('#feed').firstChild.remove();
  }
  if (h.finished && $('#result').hidden && !h.shown) { h.shown = true; showResult(h.finished); }
}
$('#spectate').addEventListener('click', () => match?.nextSpectate());

// ---------- цикл ----------
let last = 0, acc = { frames: 0, time: 0, fps: 0 };
function frame(now) {
  requestAnimationFrame(frame);
  if (document.hidden) { last = now; return; }
  // ограничение частоты кадров экономит батарею
  const min = 1000 / settings.fps;
  if (now - last < min - 1.5) return;
  const dt = Math.min(0.1, (now - (last || now)) / 1000); last = now;
  const time = now / 1000;
  if (match) {
    match.update(dt, time, controls.read());
    updateHud();
    renderer.render(match.scene, match.camera);
  } else {
    lobby.update(dt, time);
    renderer.render(lobby.scene, lobby.camera);
  }
  acc.frames++; acc.time += dt;
  if (acc.time >= 1.5) {
    acc.fps = acc.frames / acc.time; acc.frames = 0; acc.time = 0;
    // разрешение подстраивается под устройство
    if (settings.autoScale) {
      const goal = Math.min(settings.fps, 60);
      const next = acc.fps < goal * 0.85 ? Math.max(0.6, dyn - 0.1) : acc.fps > goal * 0.97 ? Math.min(1, dyn + 0.05) : dyn;
      if (next !== dyn) { dyn = next; resize(); }
    }
    $('#fps').textContent = settings.showFps ? `${Math.round(acc.fps)} fps` : '';
  }
}

async function start() {
  applyQuality();
  envMap = makeEnvironment(renderer);
  await loadTextures(Math.min(8, renderer.capabilities.getMaxAnisotropy())).ready;
  buildLobby();
  setVolume(settings.volume);
  renderMenu();
  document.body.className = 'lobby';
  requestAnimationFrame(frame);
  // для автотестов
  window.cbd = { get match() { return match; }, profile, settings, controls, renderer, startMatch };
}
start().catch((e) => { $('#boot').textContent = `Не удалось запустить графику: ${e.message}`; });

// Автотесты правил и ботов: node tests/sim.test.mjs
import assert from 'node:assert/strict';
import { Game, NEED_GENS } from '../src/sim/game.js';
import { Bots } from '../src/sim/ai.js';
import { buildMap } from '../src/sim/map.js';
import { Grid } from '../src/sim/grid.js';
import { defaultProfile, applyReward, buy } from '../src/sim/data.js';

let passed = 0;
const test = (name, fn) => { fn(); passed++; console.log('ok -', name); };
const DT = 1 / 30;
const run = (g, sec, before) => { for (let t = 0; t < sec && !g.over; t += DT) { before?.(); g.step(DT); } };
const fresh = () => { const g = new Game({ seed: 7, player: null }); g.killer.wait = 0; return g; };

test('все интерактивные объекты достижимы', () => {
  const map = buildMap(), g = new Game({ seed: 1 }), grid = g.grid;
  const [kx, ky] = map.killerSpawn;
  const targets = [...g.gens, ...g.hooks, ...g.chests, ...g.pallets, ...g.gates.map((x) => g.gatePoint(x)), ...map.survivorSpawns.map(([x, y]) => ({ x: x + 0.5, y: y + 0.5 }))];
  for (const t of targets) {
    const path = grid.path(kx + 0.5, ky + 0.5, t.x, t.y);
    assert.ok(path, `нет пути к ${t.x},${t.y}`);
    const end = path[path.length - 1];
    assert.ok(Math.hypot(end.x - t.x, end.y - t.y) < 1.6, `слишком далеко от ${t.x},${t.y}`);
  }
  assert.equal(new Grid(map).wall(-1, 0), true);
});

test('доска стоит в проёме: упав, перекрывает его', () => {
  const g = fresh();
  for (const p of g.pallets) {
    for (let i = 0; i < 2; i++) assert.equal(g.grid.wall(p.cx + p.dx * i, p.cy + p.dy * i), false, `доска ${p.id} в стене`);
  }
});

test('удар ранит, второй удар валит', () => {
  const g = fresh(), s = g.survivors[0], k = g.killer;
  s.x = 25.5; s.y = 24.5; k.x = 24.3; k.y = 24.5;
  k.input.face = 0; k.input.attack = true;
  run(g, 0.5); assert.equal(s.state, 'injured');
  k.input.attack = false; k.cooldown = 0; s.x = k.x + 1.1; s.y = k.y; s.burst = 0;
  k.input.attack = true; run(g, 0.5); assert.equal(s.state, 'downed');
});

test('поднять, повесить, снять, третий крюк убивает', () => {
  const g = fresh(), s = g.survivors[0], k = g.killer, o = g.survivors[1], h = g.hooks[6];
  s.state = 'downed'; s.x = h.x - 1.2; s.y = h.y; k.x = s.x - 0.5; k.y = s.y;
  k.input.action = true; run(g, 1.6); assert.equal(s.state, 'carried');
  k.input.action = false; run(g, 0.1);
  k.x = h.x - 1; k.y = h.y; k.input.action = true; run(g, 2.4); assert.equal(s.state, 'hooked'); assert.equal(s.hooks, 1);
  k.input.action = false; k.x = 3.5; k.y = 3.5;
  o.x = h.x + 1; o.y = h.y; o.input.action = true; run(g, 1.6); assert.equal(s.state, 'injured');
  s.hooks = 2; s.state = 'carried'; k.carry = s; k.x = h.x - 1; k.y = h.y; o.input.action = false; k.input.action = true; run(g, 2.4);
  assert.equal(s.state, 'dead');
});

test('вырваться из рук', () => {
  const g = fresh(), s = g.survivors[0], k = g.killer;
  s.state = 'carried'; k.carry = s;
  run(g, 16); assert.equal(s.state, 'injured'); assert.equal(k.carry, null);
});

test('доска оглушает, перекрывает путь, перелезается и ломается', () => {
  const g = fresh(), s = g.survivors[0], k = g.killer, p = g.pallets.find((x) => x.dy === 0);
  s.x = p.x; s.y = p.y - 0.9; k.x = p.x; k.y = p.y + 0.4;
  s.input.action = true; g.step(DT);
  assert.equal(p.state, 'down'); assert.ok(k.stun > 0);
  assert.ok(g.grid.blocked(p.cx, p.cy));
  const before = Math.sign(s.y - p.y);
  s.input.action = true; run(g, 1); assert.equal(Math.sign(s.y - p.y), -before, 'не перелез');
  s.input.action = false; k.stun = 0; k.x = p.x; k.y = p.y + 0.9; s.x = 3.5; s.y = 3.5;
  k.input.action = true; run(g, 3); assert.equal(p.state, 'broken'); assert.equal(g.grid.blocked(p.cx, p.cy), false);
});

test('генераторы питают ворота, ворота выпускают', () => {
  const g = fresh(), s = g.survivors[0];
  g.killer.wait = 9999;
  for (let i = 0; i < NEED_GENS; i++) g.finishGen(g.gens[i]);
  const gate = g.gates[0];
  s.x = gate.x + 0.3; s.y = gate.y + 1; s.input.action = true; run(g, 15);
  assert.equal(gate.open, true);
  s.input.action = false; s.input.my = -1; run(g, 1.5);
  assert.equal(s.state, 'escaped');
});

test('прогрессия и покупки', () => {
  const p = defaultProfile();
  applyReward(p, { score: 2000, won: true });
  assert.equal(p.embers, 460); assert.equal(p.wins, 1);
  assert.equal(buy(p, 'quiet', 250), true); assert.equal(buy(p, 'quiet', 250), false); assert.equal(buy(p, 'knight', 600), false);
});

test('матчи ботов заканчиваются и побеждают обе стороны', () => {
  const N = Number(process.env.MATCHES || 60);
  const tally = { killer: 0, survivors: 0, draw: 0 };
  let gens = 0, hooks = 0, time = 0, stuckMatches = 0;
  for (let n = 0; n < N; n++) {
    const g = new Game({ seed: 1000 + n * 7919, player: null, killer: n % 2 ? 'knight' : 'butcher' });
    const bots = new Bots(g, 'normal');
    while (!g.over && g.time < 900) {
      bots.step(DT); g.step(DT);
      for (const e of [g.killer, ...g.survivors]) assert.ok(Number.isFinite(e.x) && Number.isFinite(e.y), 'NaN');
      for (const e of g.events) if (e.type === 'hooked') hooks++;
      g.events.length = 0;
    }
    if (!g.over) { stuckMatches++; console.log('  не закончился', n, g.gensDone, g.survivors.map((s) => s.state)); continue; }
    tally[g.over.winner]++; gens += g.gensDone; time += g.time;
  }
  console.log('  итоги', tally, 'ген/матч', (gens / N).toFixed(1), 'крюков/матч', (hooks / N).toFixed(1), 'сек', (time / N).toFixed(0));
  assert.equal(stuckMatches, 0);
  assert.ok(tally.killer >= N * 0.15, 'маньяк почти не побеждает');
  assert.ok(tally.survivors >= N * 0.15, 'выжившие почти не побеждают');
});

console.log(`\n${passed} тестов пройдено`);

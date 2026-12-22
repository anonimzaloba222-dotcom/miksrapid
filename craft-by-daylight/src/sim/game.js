// Правила матча. Без графики: работает и в игре, и в тестах.
import { buildMap } from './map.js';
import { Grid } from './grid.js';
import { SURVIVORS, KILLERS } from './data.js';

export const NEED_GENS = 5;
export const TUNE = {
  repair: 34, heal: 14, gate: 14, chest: 7, hookStage: 60, unhook: 1.4, pickup: 1.4, hook: 2.2, wiggle: 15,
  breakPallet: 2.4, kick: 1.8, collapse: 120, bleedout: 150, run: 4.0, walk: 2.3, crouch: 1.2, carry: 3.8,
};
const R = 0.32;
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const angDiff = (a, b) => Math.atan2(Math.sin(a - b), Math.cos(a - b));
export { dist, angDiff };

export function emptyInput() { return { mx: 0, my: 0, run: false, crouch: false, action: false, attack: false, item: false, skill: false, face: null }; }

export class Game {
  // opts: { seed, player: 0..3 (выживший) | 'killer' | null, survivor, killer, perks: {survivor:[], killer:[]} }
  constructor(opts = {}) {
    let s = (opts.seed ?? 1) >>> 0 || 1;
    this.rnd = () => { s ^= s << 13; s >>>= 0; s ^= s >> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
    this.map = buildMap();
    this.grid = new Grid(this.map);
    this.time = 0; this.over = null; this.events = []; this.marks = [];
    this.gensDone = 0; this.collapse = null;
    this.gens = this.map.generators.map((g, i) => ({ id: i, x: g.x + 0.5, y: g.y + 0.5, p: 0, done: false, regress: false, workers: 0, kickedAt: -99 }));
    for (const g of this.gens) this.grid.solid[Math.floor(g.y) * this.grid.W + Math.floor(g.x)] = 4;
    this.hooks = this.map.hooks.map((h, i) => ({ id: i, x: h.x + 0.5, y: h.y + 0.5, who: null }));
    this.pallets = this.map.pallets.map((p, i) => ({ id: i, ...p, x: p.x + 0.5 + p.dx * 0.5, y: p.y + 0.5 + p.dy * 0.5, cx: p.x, cy: p.y, state: 'up' }));
    this.chests = this.map.chests.map((c, i) => ({ id: i, x: c.x + 0.5, y: c.y + 0.5, p: 0, open: false }));
    for (const c of this.chests) this.grid.solid[Math.floor(c.y) * this.grid.W + Math.floor(c.x)] = 4;
    this.gates = this.map.gates.map((g, i) => ({ id: i, x: g.x + 0.5, y: g.y + 0.5, ex: g.ex, ey: g.ey, p: 0, open: false }));

    const order = [...SURVIVORS];
    if (typeof opts.player === 'number' && opts.survivor) {
      const i = order.findIndex((c) => c.id === opts.survivor);
      if (i >= 0) [order[opts.player], order[i]] = [order[i], order[opts.player]];
    }
    const perks = opts.perks || { survivor: [], killer: [] };
    this.survivors = order.map((c, i) => {
      const [x, y] = this.map.survivorSpawns[i];
      return {
        kind: 'survivor', id: i, name: c.name, look: c, x: x + 0.5, y: y + 0.5, dir: 0, speed: 0,
        state: 'healthy', hooks: 0, hookT: 0, bleed: 0, healP: 0, wiggle: 0, burst: 0, busy: null, vault: 0, vaultFrom: null, vaultTo: null,
        item: null, action: null, skill: null, nextSkill: 3, crouch: false, input: emptyInput(), isPlayer: opts.player === i,
        perks: opts.player === i ? perks.survivor : [['handy'], ['medic'], ['quiet'], ['slippery']][i],
        score: 0, hook: null, noise: 0,
      };
    });
    const kc = KILLERS.find((k) => k.id === opts.killer) || KILLERS[0];
    this.killer = {
      kind: 'killer', def: kc, name: kc.name, x: this.map.killerSpawn[0] + 0.5, y: this.map.killerSpawn[1] + 0.5, dir: Math.PI / 2, speed: 0,
      cooldown: 0, swing: 0, stun: 0, carry: null, busy: null, action: null, chase: 0, input: emptyInput(), isPlayer: opts.player === 'killer',
      perks: opts.player === 'killer' ? perks.killer : ['brute'], score: 0, wait: 4,
    };
  }

  emit(type, data = {}) { this.events.push({ type, ...data }); }
  has(who, perk) { return who.perks.includes(perk); }
  alive() { return this.survivors.filter((s) => s.state !== 'dead' && s.state !== 'escaped'); }
  active(s) { return s.state === 'healthy' || s.state === 'injured'; }
  near(list, p, range, filter = () => true) {
    let best = null, bd = range;
    for (const o of list) { if (o === p || !filter(o)) continue; const d = dist(o, p); if (d < bd) { bd = d; best = o; } }
    return best;
  }
  gatePoint(g) { return { x: g.x - g.ex * 0.2, y: g.y - g.ey * 0.2 }; }
  // нет ли стены между персонажем и предметом (сам предмет может занимать клетку)
  reach(a, b) { const d = dist(a, b); return d < 0.9 || this.grid.sight(a.x, a.y, a.x + (b.x - a.x) * (1 - 0.8 / d), a.y + (b.y - a.y) * (1 - 0.8 / d)); }

  // Что сделает кнопка действия прямо сейчас.
  survivorOption(s) {
    if (!this.active(s) || s.vault > 0) return null;
    const opt = (type, target, label) => ({ type, target, label });
    let t = this.near(this.survivors, s, 1.5, (o) => o.state === 'hooked' && this.reach(s, o));
    if (t) return opt('unhook', t, 'Снять с крюка');
    t = this.near(this.survivors, s, 1.4, (o) => (o.state === 'downed' || (o.state === 'injured' && o.speed < 0.5)) && this.reach(s, o));
    if (t) return opt('heal', t, 'Лечить');
    let p = this.near(this.pallets, s, 1.5, (o) => o.state !== 'broken');
    if (p && p.state === 'up') return opt('drop', p, 'Уронить доску');
    if (p && p.state === 'down') return opt('vault', p, 'Перелезть');
    t = this.near(this.gates, s, 2.3, (o) => !o.open && this.gensDone >= NEED_GENS);
    if (t) return opt('gate', t, 'Открыть ворота');
    t = this.near(this.gens, s, 1.6, (o) => !o.done && this.reach(s, o));
    if (t) return opt('repair', t, 'Чинить');
    t = this.near(this.chests, s, 1.5, (o) => !o.open && !s.item && this.reach(s, o));
    if (t) return opt('chest', t, 'Обыскать');
    return null;
  }
  killerOption(k) {
    if (k.stun > 0 || k.wait > 0 || k.swing > 0) return null;
    const opt = (type, target, label) => ({ type, target, label });
    if (k.carry) {
      const h = this.near(this.hooks, k, 1.9, (o) => !o.who && this.reach(k, o));
      return h ? opt('hook', h, 'Повесить на крюк') : opt('dropBody', k.carry, 'Бросить');
    }
    const d = this.near(this.survivors, k, 1.5, (o) => o.state === 'downed' && this.reach(k, o));
    if (d) return opt('pickup', d, 'Поднять');
    const p = this.near(this.pallets, k, 1.7, (o) => o.state === 'down');
    if (p) return opt('break', p, 'Сломать доску');
    const g = this.near(this.gens, k, 1.6, (o) => !o.done && o.p > 0.03 && !o.regress && this.reach(k, o));
    if (g) return opt('kick', g, 'Пнуть генератор');
    return null;
  }

  step(dt) {
    if (this.over) return;
    this.time += dt;
    for (const g of this.gens) g.workers = 0;
    this.marks = this.marks.filter((m) => (m.t -= dt) > 0);
    this.stepKiller(this.killer, dt);
    for (const s of this.survivors) this.stepSurvivor(s, dt);
    for (const g of this.gens) if (g.regress && !g.done && !g.workers) { g.p = Math.max(0, g.p - dt / (TUNE.repair * 2.4)); if (!g.p) g.regress = false; }
    if (this.collapse !== null) {
      this.collapse -= dt;
      if (this.collapse <= 0) for (const s of this.alive()) this.kill(s);
    }
    this.checkEnd();
  }

  checkEnd() {
    if (this.over) return;
    const alive = this.alive();
    const standing = alive.filter((s) => this.active(s));
    // никого на ногах и некому помочь — матч решён
    if (alive.length && !standing.length && alive.every((s) => s.state !== 'carried' || this.killer.carry)) for (const s of alive) this.kill(s);
    if (this.alive().length) return;
    const escaped = this.survivors.filter((s) => s.state === 'escaped').length;
    const kills = 4 - escaped;
    this.over = { escaped, kills, winner: kills >= 3 ? 'killer' : escaped >= 2 ? 'survivors' : 'draw' };
    this.emit('end', this.over);
  }

  kill(s) {
    if (s.state === 'dead' || s.state === 'escaped') return;
    if (s.hook) { s.hook.who = null; s.hook = null; }
    if (this.killer.carry === s) this.killer.carry = null;
    s.state = 'dead'; s.action = null; s.skill = null;
    this.killer.score += 500;
    this.emit('death', { who: s });
  }

  hurt(s) {
    s.action = null; s.skill = null; s.healP = 0;
    this.killer.score += 300;
    if (s.state === 'healthy') { s.state = 'injured'; s.burst = 2.2; this.emit('hit', { who: s }); } else { s.state = 'downed'; s.bleed = 0; this.emit('down', { who: s }); }
  }

  stepKiller(k, dt) {
    const inp = k.input;
    k.cooldown = Math.max(0, k.cooldown - dt);
    k.speed = 0;
    if (k.wait > 0) { k.wait -= dt; return; }
    if (k.stun > 0) { k.stun -= dt; k.action = null; return; }
    if (inp.face !== null) k.dir = inp.face;
    if (k.swing > 0) {
      const before = k.swing; k.swing -= dt;
      if (!this.survivors.some((s) => this.active(s) && dist(s, k) < 0.9)) this.grid.move(k, Math.cos(k.dir) * 4.6 * dt, Math.sin(k.dir) * 4.6 * dt, 0.38);
      if (before > 0.18 && k.swing <= 0.18) {
        const hit = this.survivors.find((s) => this.active(s) && dist(s, k) < k.def.reach && (dist(s, k) < 1 || Math.abs(angDiff(Math.atan2(s.y - k.y, s.x - k.x), k.dir)) < 0.9) && this.grid.sight(k.x, k.y, s.x, s.y));
        const fast = this.has(k, 'hunger') ? 0.75 : 1;
        if (hit) { this.hurt(hit); k.cooldown = 3.1 * fast; } else { k.cooldown = 1.1 * fast; this.emit('miss'); }
      }
      return;
    }
    if (inp.attack && !k.carry && k.cooldown <= 0 && !k.action) { k.swing = 0.4; this.emit('swing'); return; }

    const opt = this.killerOption(k);
    if (inp.action && opt) {
      const brute = this.has(k, 'brute') ? 0.7 : 1;
      const need = { pickup: TUNE.pickup, hook: TUNE.hook, break: TUNE.breakPallet * k.def.breakMul * brute, kick: TUNE.kick * brute, dropBody: 0.6 }[opt.type];
      if (!k.action || k.action.type !== opt.type || k.action.target !== opt.target) k.action = { ...opt, t: 0, need };
      k.action.t += dt;
      k.dir = Math.atan2(opt.target.y - k.y, opt.target.x - k.x) || k.dir;
      if (k.action.t >= need) { this.finishKiller(k, k.action); k.action = null; }
      return;
    }
    k.action = null;

    const m = Math.hypot(inp.mx, inp.my);
    if (m > 0.05) {
      let v = (k.carry ? TUNE.carry : k.def.speed) * (k.pace || 1);
      if (k.cooldown > 0.6) v *= 0.45;
      const n = Math.max(1, m), ox = k.x, oy = k.y;
      this.grid.move(k, (inp.mx / n) * v * dt, (inp.my / n) * v * dt, 0.38);
      k.speed = Math.hypot(k.x - ox, k.y - oy) / dt;
      if (inp.face === null) k.dir = Math.atan2(inp.my, inp.mx);
    }
    if (k.carry) {
      const s = k.carry;
      s.x = k.x; s.y = k.y;
      let rate = 1 / TUNE.wiggle;
      if (this.has(s, 'slippery')) rate *= 1.3;
      if (this.has(k, 'grip')) rate *= 0.75;
      if (s.input.skill || s.input.action) rate *= 1.25;
      s.wiggle += rate * dt;
      if (s.wiggle >= 1) {
        k.carry = null; k.stun = 3 * k.def.stunMul; s.state = 'injured'; s.burst = 3; s.wiggle = 0;
        this.grid.pushOut(s, R);
        this.emit('escapeGrip', { who: s });
      }
    }
  }

  finishKiller(k, a) {
    const t = a.target;
    if (a.type === 'pickup' && t.state === 'downed') { k.carry = t; t.state = 'carried'; t.wiggle = 0; this.emit('pickup', { who: t }); }
    if (a.type === 'dropBody') { t.state = 'downed'; k.carry = null; t.x = k.x; t.y = k.y; this.emit('dropBody', { who: t }); }
    if (a.type === 'hook' && k.carry && !t.who) {
      const s = k.carry; k.carry = null;
      s.state = 'hooked'; s.hooks += 1; s.x = t.x; s.y = t.y; s.hook = t; t.who = s;
      s.hookT = s.hooks >= 2 ? TUNE.hookStage : TUNE.hookStage * 2;
      k.score += 400; k.lastHook = t;
      this.emit('hooked', { who: s, hook: t });
      if (s.hooks >= 3) this.kill(s);
    }
    if (a.type === 'break' && t.state === 'down') { t.state = 'broken'; this.setPallet(t, 0); k.score += 100; this.emit('break', { pallet: t }); }
    if (a.type === 'kick' && !t.done) { t.regress = true; t.p = Math.max(0, t.p - 0.05); t.kickedAt = this.time; k.score += 100; this.emit('kick', { gen: t }); }
  }

  setPallet(p, v) {
    for (let i = 0; i < 2; i++) this.grid.pallet[(p.cy + p.dy * i) * this.grid.W + p.cx + p.dx * i] = v;
  }

  stepSurvivor(s, dt) {
    const inp = s.input, k = this.killer;
    s.speed = 0; s.noise = Math.max(0, s.noise - dt);
    if (s.state === 'dead' || s.state === 'escaped' || s.state === 'carried') { s.action = null; return; }
    if (s.state === 'hooked') {
      s.hookT -= dt;
      if (s.hookT <= TUNE.hookStage && s.hooks < 2) { s.hooks = 2; this.emit('hookStage', { who: s }); }
      if (s.hookT <= 0) this.kill(s);
      return;
    }
    if (s.vault > 0) {
      s.vault -= dt;
      const f = Math.min(1, 1 - s.vault / 0.8);
      s.x = s.vaultFrom.x + (s.vaultTo.x - s.vaultFrom.x) * f; s.y = s.vaultFrom.y + (s.vaultTo.y - s.vaultFrom.y) * f;
      return;
    }
    if (s.state === 'downed') {
      s.bleed += dt;
      if (s.bleed >= TUNE.bleedout) { this.kill(s); return; }
    }
    if (s.item && s.item.type === 'medkit' && inp.item && s.state === 'injured') {
      s.healP += dt / 18; s.item.left -= dt / 18;
      if (s.healP >= 1) { s.state = 'healthy'; s.healP = 0; this.emit('healed', { who: s }); }
      if (s.item.left <= 0 || s.state === 'healthy') s.item = null;
      s.action = { type: 'selfheal', t: s.healP, need: 1, target: s };
      return;
    }

    const opt = this.survivorOption(s);
    if (inp.action && opt) {
      if (opt.type === 'drop') { if (!s.action) this.dropPallet(s, opt.target); inp.action = false; return; }
      if (opt.type === 'vault') { this.startVault(s, opt.target); return; }
      if (!s.action || s.action.type !== opt.type || s.action.target !== opt.target) { s.action = { ...opt, t: 0, need: 1 }; s.nextSkill = 2.5 + this.rnd() * 4; }
      this.work(s, dt);
      return;
    }
    s.action = null; s.skill = null;

    const m = Math.hypot(inp.mx, inp.my);
    s.crouch = inp.crouch && s.state !== 'downed';
    if (m > 0.05) {
      let v = s.state === 'downed' ? 0.7 : s.crouch ? TUNE.crouch : inp.run ? TUNE.run : TUNE.walk;
      if (s.burst > 0 && s.state !== 'downed') v = TUNE.run * 1.5;
      const n = Math.max(1, m), ox = s.x, oy = s.y;
      this.grid.move(s, (inp.mx / n) * v * dt, (inp.my / n) * v * dt, R);
      s.speed = Math.hypot(s.x - ox, s.y - oy) / dt;
      s.dir = Math.atan2(inp.my, inp.mx);
      if (s.speed > 3.2) {
        s.noise = 0.5;
        if (this.rnd() < dt * 5) this.marks.push({ x: s.x, y: s.y, t: this.has(s, 'quiet') ? 3 : 6 });
      }
    }
    s.burst = Math.max(0, s.burst - dt);
    // выход
    for (const g of this.gates) {
      if (g.open && s.state !== 'downed' && dist(s, this.gatePoint(g)) < 1.3) {
        s.state = 'escaped'; s.score += 1000; this.emit('escaped', { who: s }); return;
      }
    }
    // уползти в открытые ворота тоже можно
    for (const g of this.gates) if (g.open && s.state === 'downed' && dist(s, this.gatePoint(g)) < 1) { s.state = 'escaped'; this.emit('escaped', { who: s }); }
    if (dist(s, k) < 8 && k.chase > 0 && s.speed > 3) s.score += dt * 8;
  }

  dropPallet(s, p) {
    p.state = 'down';
    this.setPallet(p, 1);
    const k = this.killer;
    if (dist(k, p) < 1.5) { k.stun = 2.5 * k.def.stunMul; k.action = null; k.swing = 0; if (k.carry) { const c = k.carry; k.carry = null; c.state = 'injured'; c.burst = 3; c.x = s.x; c.y = s.y; } s.score += 400; this.emit('stun'); }
    // никто не должен застрять внутри доски
    for (const e of [s, k]) this.grid.pushOut(e, e === k ? 0.38 : R);
    s.score += 100;
    this.emit('drop', { pallet: p });
  }

  startVault(s, p) {
    const across = p.dx ? { x: 0, y: 1 } : { x: 1, y: 0 };
    const side = (s.x - p.x) * across.x + (s.y - p.y) * across.y > 0 ? -1 : 1;
    const along = p.dx ? { x: Math.max(p.cx + 0.4, Math.min(s.x, p.cx + 1.6)), y: p.y } : { x: p.x, y: Math.max(p.cy + 0.4, Math.min(s.y, p.cy + 1.6)) };
    const to = { x: along.x + across.x * side * 0.9, y: along.y + across.y * side * 0.9 };
    if (this.grid.blocked(Math.floor(to.x), Math.floor(to.y))) return;
    s.vault = 0.8; s.vaultFrom = { x: s.x, y: s.y }; s.vaultTo = to; s.action = null;
    s.dir = Math.atan2(to.y - s.y, to.x - s.x);
    this.emit('vault', { who: s });
  }

  work(s, dt) {
    const a = s.action, t = a.target;
    s.dir = Math.atan2(t.y - s.y, t.x - s.x);
    if (a.type === 'repair') {
      t.workers += 1; t.regress = false;
      let rate = (dt / TUNE.repair) * (this.has(s, 'handy') ? 1.12 : 1) * (t.workers > 1 ? 0.8 : 1);
      if (s.item?.type === 'toolbox') { rate *= 1.5; s.item.left -= dt / 30; if (s.item.left <= 0) s.item = null; }
      t.p += rate; s.score += dt * 10;
      this.skillCheck(s, t, dt);
      if (t.p >= 1 && !t.done) this.finishGen(t);
      a.t = t.p;
    } else if (a.type === 'heal') {
      t.healP += (dt / TUNE.heal) * (this.has(s, 'medic') ? 1.35 : 1); a.t = t.healP; s.score += dt * 20;
      if (t.healP >= 1) { t.healP = 0; t.state = t.state === 'downed' ? 'injured' : 'healthy'; s.action = null; this.emit('healed', { who: t }); }
    } else if (a.type === 'unhook') {
      a.t += dt / TUNE.unhook;
      if (a.t >= 1) {
        t.hook.who = null; t.hook = null; t.state = 'injured'; t.burst = 3; t.healP = 0;
        this.grid.pushOut(t, R);
        s.score += 500; s.action = null; this.emit('unhooked', { who: t });
      }
    } else if (a.type === 'gate') {
      t.p += dt / TUNE.gate; a.t = t.p; s.score += dt * 15;
      if (t.p >= 1) {
        t.p = 1; t.open = true; s.action = null;
        if (this.collapse === null) this.collapse = TUNE.collapse;
        this.emit('gateOpen', { gate: t });
      }
    } else if (a.type === 'chest') {
      t.p += dt / TUNE.chest; a.t = t.p;
      if (t.p >= 1) { t.open = true; s.item = { type: this.rnd() < 0.5 ? 'medkit' : 'toolbox', left: 1 }; s.action = null; s.score += 100; this.emit('item', { who: s }); }
    }
  }

  skillCheck(s, gen, dt) {
    const k = s.skill;
    if (!k) {
      s.nextSkill -= dt;
      if (s.nextSkill <= 0) { s.skill = { t: 0, at: 0.45 + this.rnd() * 0.35, size: 0.13 }; this.emit('skill', { who: s }); }
      return;
    }
    k.t += dt / 1.3;
    const press = s.input.skill;
    if (!press && k.t <= k.at + k.size) return;
    if (press && k.t >= k.at - 0.02 && k.t <= k.at + k.size + 0.02) { gen.p += 0.025; s.score += 60; this.emit('skillOk', { who: s }); } else {
      gen.p = Math.max(0, gen.p - 0.08); this.emit('boom', { gen, who: s });
    }
    s.input.skill = false; s.skill = null; s.nextSkill = 3 + this.rnd() * 6;
  }

  finishGen(g) {
    g.done = true; g.p = 1; g.regress = false;
    this.gensDone += 1;
    this.emit('genDone', { gen: g });
    if (this.gensDone === NEED_GENS) {
      this.emit('power');
      for (const s of this.survivors) if (this.has(s, 'adrenaline') && this.active(s)) { s.state = 'healthy'; s.burst = 3; }
    }
  }
}

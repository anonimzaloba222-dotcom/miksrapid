// Боты: выжившие и маньяк. Управляют персонажами только через input, как игрок.
import { dist, angDiff, emptyInput, NEED_GENS } from './game.js';

export const DIFFICULTY = {
  easy: { pace: 0.87, chaseMax: 22, react: 0.8, sight: 13, skill: 0.7, hearing: 5, lead: 0, mercy: 1.6 },
  normal: { pace: 0.89, chaseMax: 26, react: 0.5, sight: 17, skill: 0.85, hearing: 8, lead: 0.3, mercy: 0.8 },
  hard: { pace: 0.96, chaseMax: 45, react: 0.15, sight: 22, skill: 0.95, hearing: 11, lead: 0.6, mercy: 0 },
};

// ведёт персонажа к точке; возвращает расстояние до неё
function steer(game, e, mem, target, dt) {
  const grid = game.grid, inp = e.input;
  const d = dist(e, target);
  mem.repath = (mem.repath || 0) - dt;
  if (grid.walkLine(e.x, e.y, target.x, target.y, 0.35)) { mem.path = null; aim(inp, e, target); return d; }
  if (!mem.path || mem.repath <= 0 || dist(mem.goal, target) > 1.5) {
    mem.path = grid.path(e.x, e.y, target.x, target.y); mem.goal = { x: target.x, y: target.y }; mem.repath = 0.7; mem.i = 1;
  }
  const p = mem.path;
  if (!p) { aim(inp, e, target); return d; }
  while (mem.i < p.length - 1 && (dist(e, p[mem.i]) < 0.45 || grid.walkLine(e.x, e.y, p[mem.i + 1].x, p[mem.i + 1].y, 0.36))) mem.i++;
  aim(inp, e, p[Math.min(mem.i, p.length - 1)]);
  return d;
}
function aim(inp, e, t) {
  const d = Math.hypot(t.x - e.x, t.y - e.y) || 1;
  inp.mx = (t.x - e.x) / d; inp.my = (t.y - e.y) / d;
}

export class Bots {
  constructor(game, difficulty = 'normal') {
    this.game = game; this.d = DIFFICULTY[difficulty] || DIFFICULTY.normal;
    this.mem = game.survivors.map(() => ({ think: 0, stuck: 0, danger: 0 }));
    this.k = { think: 0, stuck: 0, target: null, lastSeen: null, chaseT: 0, ignore: null, ignoreT: 0 };
  }
  step(dt) {
    const g = this.game;
    g.survivors.forEach((s, i) => { if (!s.isPlayer) this.survivor(s, this.mem[i], dt); });
    if (!g.killer.isPlayer) { g.killer.pace = this.d.pace; this.killer(g.killer, this.k, dt); }
    else g.killer.chase = g.survivors.some((s) => g.active(s) && this.sees(g.killer, s, 14, 1.2)) ? 2 : Math.max(0, g.killer.chase - dt);
  }

  sees(k, s, range, cone = 1.4) {
    const d = dist(k, s);
    if (d > range * (s.crouch ? 0.55 : 1)) return false;
    if (d > 3 && Math.abs(angDiff(Math.atan2(s.y - k.y, s.x - k.x), k.dir)) > cone) return false;
    return this.game.grid.sight(k.x, k.y, s.x, s.y);
  }

  // спасает тот из здоровых, кто ближе всех к крюку
  rescuer(s, hooked) {
    const g = this.game, cost = (o) => dist(o, hooked) + (o.state === 'injured' ? 12 : 0);
    return !g.survivors.some((o) => o !== s && !o.isPlayer && g.active(o) && cost(o) < cost(s) - 0.5);
  }

  // точка подальше от маньяка, предпочтительно за стеной или у стоящей доски
  fleePoint(s) {
    const g = this.game, k = g.killer;
    let best = null, bs = -1e9;
    for (let i = 0; i < 26; i++) {
      const a = g.rnd() * Math.PI * 2, r = 5 + g.rnd() * 13;
      const p = { x: s.x + Math.cos(a) * r, y: s.y + Math.sin(a) * r };
      if (g.grid.wall(Math.floor(p.x), Math.floor(p.y))) continue;
      let score = dist(p, k) - dist(p, s) * 0.45;
      if (!g.grid.sight(k.x, k.y, p.x, p.y)) score += 6;
      score += Math.cos(angDiff(a, Math.atan2(s.y - k.y, s.x - k.x))) * 6;
      if (g.near(g.pallets, p, 4, (x) => x.state === 'up')) score += 3;
      if (score > bs) { bs = score; best = p; }
    }
    return best || { x: s.x, y: s.y };
  }

  survivor(s, m, dt) {
    const g = this.game, k = g.killer, inp = s.input;
    const skillPress = s.skill && !m.skillDecided ? null : inp.skill;
    Object.assign(inp, emptyInput(), { skill: !!skillPress });
    if (!g.active(s)) {
      if (s.state === 'downed') { const h = g.near(g.survivors, s, 30, (o) => g.active(o)); if (h && dist(h, s) > 1.2 && dist(k, s) > 6) steer(g, s, m, h, dt); }
      if (s.state === 'carried') inp.skill = true;
      return;
    }
    // проверка реакции
    if (s.skill) {
      if (!m.skillDecided) { m.skillDecided = true; m.skillAt = g.rnd() < this.d.skill ? s.skill.at + s.skill.size * 0.4 : s.skill.at - 0.15; }
      inp.skill = s.skill.t >= m.skillAt;
    } else m.skillDecided = false;

    const kd = dist(s, k);
    m.avoidT = Math.max(0, (m.avoidT || 0) - dt);
    const facing = Math.abs(angDiff(Math.atan2(s.y - k.y, s.x - k.x), k.dir)) < 1.1;
    const heard = kd < 6 || (kd < 13 && facing && g.grid.sight(s.x, s.y, k.x, k.y));
    m.danger = heard && !k.carry && k.wait <= 0 ? 2.2 : Math.max(0, m.danger - dt);
    const rescueNow = g.near(g.survivors, s, 1.6, (o) => o.state === 'hooked');

    if (rescueNow && kd > 4) { inp.action = true; return; }
    const onHook = g.survivors.find((o) => o.state === 'hooked');
    const saving = onHook && s.state === 'healthy' && kd > 7 && dist(onHook, k) > 6 && this.rescuer(s, onHook);
    if (m.danger > 0 && kd < 13 && !saving) {
      // доска: ронять, когда маньяк уже рядом
      const opt = g.survivorOption(s);
      if (opt?.type === 'drop' && kd < 3.4 && dist(k, opt.target) < 2.6) { inp.action = true; return; }
      if (opt?.type === 'vault' && kd < 4 && (k.x - opt.target.x) * (s.x - opt.target.x) + (k.y - opt.target.y) * (s.y - opt.target.y) > 0) { inp.action = true; return; }
      m.think -= dt;
      if (!m.flee || m.think <= 0 || dist(s, m.flee) < 1.2) { m.flee = this.fleePoint(s); m.think = 1.1; }
      if (m.gen) { m.avoid = m.gen; m.avoidT = 10; m.gen = null; }
      steer(g, s, m, m.flee, dt);
      inp.run = true;
      this.unstick(s, m, dt);
      return;
    }

    // самолечение аптечкой
    if (s.item?.type === 'medkit' && s.state === 'injured' && kd > 14) { inp.item = true; return; }

    let goal = null, act = false, range = 1.2;
    const hooked = g.survivors.find((o) => o.state === 'hooked');
    const active = g.survivors.filter((o) => o !== s && g.active(o));
    const iAmRescuer = hooked && this.rescuer(s, hooked);
    const downed = g.survivors.find((o) => o.state === 'downed' && dist(o, k) > 7);
    const hurtMate = g.near(g.survivors, s, 10, (o) => o.state === 'injured' && !o.isPlayer);
    if (hooked && iAmRescuer && (dist(hooked, k) > 6 || hooked.hookT < 20)) { goal = hooked; act = true; }
    else if (downed) { goal = downed; act = true; }
    else if (g.gensDone >= NEED_GENS) {
      const open = g.near(g.gates, s, 99, (o) => o.open);
      if (open) { goal = g.gatePoint(open); range = 0; } else { goal = g.near(g.gates, s, 99, (o) => !o.open); act = true; range = 1.8; }
    } else if (hurtMate && (s.state === 'healthy' || s.id < hurtMate.id)) {
      // раненые останавливаются и лечат друг друга по очереди
      goal = hurtMate; act = true;
    } else if (s.state === 'injured' && g.survivors.some((o) => o !== s && o.state === 'healthy' && dist(o, s) < 12)) {
      return; // ждём лекаря
    } else {
      if (!s.item) { const c = g.near(g.chests, s, 6, (o) => !o.open); if (c) { goal = c; act = true; } }
      if (!goal) {
        let bs = -1e9;
        for (const gen of g.gens) {
          if (gen.done) continue;
          const mates = active.filter((o) => dist(o, gen) < 2.5).length;
          const score = gen.p * 25 - dist(s, gen) - mates * 6 - (dist(k, gen) < 10 ? 25 : 0) + (gen === m.gen ? 14 : 0) - (gen === m.avoid && m.avoidT > 0 ? 35 : 0);
          if (score > bs) { bs = score; goal = gen; }
        }
        act = true; range = 1.4; m.gen = goal;
      }
    }
    if (!goal) return;
    const d = dist(s, goal);
    if (act && d <= range && g.reach(s, goal)) {
      const opt = g.survivorOption(s);
      if (opt && opt.type !== 'drop' && opt.type !== 'vault') { inp.action = true; return; }
    }
    steer(g, s, m, goal, dt);
    inp.run = d > 6 || goal === hooked;
    // перелезть упавшую доску по дороге
    const p = g.near(g.pallets, s, 1.3, (o) => o.state === 'down');
    if (p && m.path && m.path.slice(m.i, m.i + 3).some((n) => dist(n, p) < 1.2)) inp.action = true;
    this.unstick(s, m, dt);
  }

  unstick(e, m, dt) {
    if (e.speed < 0.3 && (e.input.mx || e.input.my)) m.stuck += dt; else m.stuck = 0;
    if (m.stuck > 0.6) {
      m.path = null; m.flee = null; m.repath = 0;
      const a = this.game.rnd() * Math.PI * 2; e.input.mx = Math.cos(a); e.input.my = Math.sin(a);
      if (m.stuck > 0.9) m.stuck = 0;
    }
  }

  killer(k, m, dt) {
    const g = this.game, inp = k.input, d = this.d;
    Object.assign(inp, emptyInput());
    k.chase = Math.max(0, k.chase - dt);
    m.ignoreT = Math.max(0, m.ignoreT - dt);
    if (k.wait > 0 || k.stun > 0) return;
    if (k.action) { inp.action = true; return; }

    if (k.carry) {
      const h = g.near(g.hooks, k, 99, (o) => !o.who);
      if (h) { if (dist(k, h) < 1.7 && g.reach(k, h)) inp.action = true; else steer(g, k, m, h, dt); }
      this.unstick(k, m, dt);
      return;
    }
    // только что повесил — отходит, чтобы дать шанс на спасение
    const downed = g.near(g.survivors, k, 40, (o) => o.state === 'downed');
    if (downed) {
      if (dist(k, downed) < 1.3 && g.reach(k, downed)) inp.action = true; else steer(g, k, m, downed, dt);
      this.unstick(k, m, dt);
      return;
    }

    // поиск цели
    let seen = null, bs = 1e9;
    for (const s of g.survivors) {
      if (!g.active(s) || (m.ignoreT > 0 && s === m.ignore)) continue;
      // не караулит крюк
      if (k.lastHook?.who && dist(s, k.lastHook) < 9 && dist(k, s) > 6) continue;
      const heard = s.noise > 0 && dist(k, s) < d.hearing;
      if (!heard && !this.sees(k, s, d.sight)) continue;
      const score = dist(k, s) - (s.state === 'injured' ? 3 : 0) - (s === m.target ? 4 : 0);
      if (score < bs) { bs = score; seen = s; }
    }
    if (seen) {
      if (m.target !== seen) { m.target = seen; m.react = d.react; m.chaseT = 0; }
      m.lastSeen = { x: seen.x, y: seen.y, vx: Math.cos(seen.dir) * seen.speed, vy: Math.sin(seen.dir) * seen.speed, t: 4 };
      k.chase = 3;
    }
    if (m.target && (!g.active(m.target) || !m.lastSeen)) m.target = null;

    if (m.lastSeen && m.target) {
      m.react = Math.max(0, (m.react || 0) - dt);
      m.lastSeen.t -= dt; m.chaseT += dt;
      const s = m.target, dd = dist(k, s);
      if (m.chaseT > d.chaseMax && dd > 4) { m.ignore = s; m.ignoreT = 15; m.target = null; return; }
      const lead = seen ? d.lead : 0;
      let goal = seen ? { x: s.x + m.lastSeen.vx * lead * Math.min(1, dd / 5), y: s.y + m.lastSeen.vy * lead * Math.min(1, dd / 5) } : m.lastSeen;
      if (g.grid.wall(Math.floor(goal.x), Math.floor(goal.y))) goal = s;
      if (m.react <= 0) {
        steer(g, k, m, goal, dt);
        if (dd < k.def.reach + 0.5 && g.grid.sight(k.x, k.y, s.x, s.y) && k.cooldown <= 0) {
          inp.face = Math.atan2(s.y - k.y, s.x - k.x); inp.attack = true;
        }
      }
      const p = g.near(g.pallets, k, 1.6, (o) => o.state === 'down');
      if (p && (k.speed < 1 || m.path?.slice(m.i, m.i + 3).some((n) => dist(n, p) < 1.2))) inp.action = true;
      if ((!seen && dist(k, m.lastSeen) < 1.2) || m.lastSeen.t <= 0) { m.target = null; m.lastSeen = null; }
      this.unstick(k, m, dt);
      return;
    }

    // патруль генераторов
    const opt = g.killerOption(k);
    if (opt?.type === 'kick' && opt.target.p > 0.15) { inp.action = true; return; }
    if (opt?.type === 'break') { inp.action = true; return; }
    m.think -= dt;
    if (!m.patrol || m.think <= 0 || dist(k, m.patrol) < 2) {
      const list = g.gensDone >= NEED_GENS ? g.gates.map((x) => g.gatePoint(x)) : g.gens.filter((x) => !x.done);
      let best = null, score = -1e9;
      for (const t of list) {
        const sc = (t.p || 0) * 30 + g.rnd() * 22 - dist(k, t) * 0.3 - (dist(k, t) < 4 ? 30 : 0) - (k.lastHook?.who && dist(t, k.lastHook) < 14 ? 45 : 0);
        if (sc > score) { score = sc; best = t; }
      }
      // метки бега выдают выживших
      const mark = g.marks.length && g.near(g.marks, k, d.sight * 0.7, (x) => g.grid.sight(k.x, k.y, x.x, x.y));
      m.patrol = mark || best; m.think = mark ? 1.5 : 9;
      if (g.killer.perks.includes('hearing')) { const w = g.gens.find((x) => x.workers && !x.done); if (w && g.rnd() < 0.5) m.patrol = w; }
    }
    if (m.patrol) steer(g, k, m, m.patrol, dt);
    this.unstick(k, m, dt);
  }
}

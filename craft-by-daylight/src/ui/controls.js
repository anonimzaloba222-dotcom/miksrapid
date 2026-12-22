// Мультитач: плавающий джойстик слева, обзор пальцем справа, настраиваемые кнопки.
export const DEFAULT_HUD = {
  // позиция центра кнопки в долях экрана, размер в px при высоте 400
  action: { x: 0.87, y: 0.56, s: 86 },
  attack: { x: 0.9, y: 0.8, s: 96 },
  run: { x: 0.9, y: 0.8, s: 96 },
  crouch: { x: 0.78, y: 0.86, s: 70 },
  item: { x: 0.76, y: 0.66, s: 62 },
  stick: { x: 0.15, y: 0.72, s: 130 },
  opacity: 0.75,
};
const LABELS = { action: 'Действие', attack: 'Удар', run: 'Бег', crouch: 'Присесть', item: 'Аптечка', stick: '' };

export class Controls {
  constructor(el, settings, onLayoutChange) {
    this.el = el; this.settings = settings; this.onLayoutChange = onLayoutChange;
    this.move = { x: 0, y: 0 }; this.look = { x: 0, y: 0 }; this.held = {}; this.taps = {}; this.keys = {};
    this.pointers = new Map(); this.buttons = {}; this.editing = false; this.role = 'survivor';
    el.addEventListener('pointerdown', (e) => this.down(e));
    el.addEventListener('pointermove', (e) => this.moveEv(e));
    for (const n of ['pointerup', 'pointercancel']) el.addEventListener(n, (e) => this.up(e));
    el.addEventListener('contextmenu', (e) => e.preventDefault());
    addEventListener('keydown', (e) => { this.keys[e.code] = true; if (!e.repeat) this.tapKey(e.code); });
    addEventListener('keyup', (e) => { this.keys[e.code] = false; });
    addEventListener('resize', () => this.layout());
    addEventListener('blur', () => this.reset());
  }
  tapKey(code) {
    const map = { KeyE: 'action', Space: 'skill', KeyF: 'attack', KeyC: 'crouch', ShiftLeft: 'run', KeyQ: 'item' };
    if (map[code]) this.taps[map[code]] = true;
  }
  conf(id) { return { ...DEFAULT_HUD[id], ...(this.settings.hud?.[id] || {}) }; }
  setRole(role) {
    this.role = role; this.reset(); this.el.textContent = ''; this.buttons = {};
    this.stick = document.createElement('div'); this.stick.className = 'stick'; this.stick.dataset.id = 'stick';
    this.knob = document.createElement('i'); this.stick.appendChild(this.knob); this.el.appendChild(this.stick);
    for (const id of role === 'killer' ? ['action', 'attack'] : ['action', 'run', 'crouch', 'item']) {
      const b = document.createElement('div'); b.className = `tbtn tbtn-${id}`; b.dataset.id = id;
      b.innerHTML = `<span>${LABELS[id]}</span>`; this.el.appendChild(b); this.buttons[id] = b;
    }
    this.layout();
  }
  layout() {
    const k = Math.min(1.6, Math.max(0.8, innerHeight / 400)), op = this.settings.hud?.opacity ?? DEFAULT_HUD.opacity;
    const all = { ...this.buttons, ...(this.stick ? { stick: this.stick } : {}) };
    for (const [id, b] of Object.entries(all)) {
      const c = this.conf(id), s = c.s * k;
      Object.assign(b.style, { width: `${s}px`, height: `${s}px`, left: `${c.x * innerWidth - s / 2}px`, top: `${c.y * innerHeight - s / 2}px`, opacity: op });
    }
  }
  show(id, on, label) {
    const b = this.buttons[id];
    if (!b) return;
    const v = on || this.editing ? '' : 'hidden';
    if (b.style.visibility !== v) b.style.visibility = v;
    if (label && b.firstChild.textContent !== label) b.firstChild.textContent = label;
  }
  reset() { this.pointers.clear(); this.move.x = this.move.y = 0; this.look.x = this.look.y = 0; this.held = {}; this.taps = {}; this.keys = {}; this.knob && (this.knob.style.transform = ''); }

  down(e) {
    e.preventDefault();
    try { this.el.setPointerCapture(e.pointerId); } catch { /* указатель уже отпущен */ }
    const id = e.target.closest('[data-id]')?.dataset.id;
    if (this.editing) { if (id) { this.pointers.set(e.pointerId, { type: 'edit', id }); this.selected = id; this.onLayoutChange?.(id); } return; }
    if (id && id !== 'stick') {
      this.pointers.set(e.pointerId, { type: 'button', id, x: e.clientX, y: e.clientY });
      this.held[id] = true; this.taps[id] = true; e.target.closest('[data-id]').classList.add('on');
      if (id === 'action') this.taps.skill = true;
      return;
    }
    if (e.clientX < innerWidth * 0.45 && ![...this.pointers.values()].some((p) => p.type === 'stick')) {
      const size = this.stick.offsetWidth;
      this.pointers.set(e.pointerId, { type: 'stick', x: e.clientX, y: e.clientY, r: size / 2 });
      this.stick.style.left = `${e.clientX - size / 2}px`; this.stick.style.top = `${e.clientY - size / 2}px`;
    } else this.pointers.set(e.pointerId, { type: 'look', x: e.clientX, y: e.clientY });
  }
  moveEv(e) {
    const p = this.pointers.get(e.pointerId);
    if (!p) return;
    if (p.type === 'edit') {
      this.settings.hud = this.settings.hud || {};
      this.settings.hud[p.id] = { ...this.conf(p.id), x: Math.min(0.96, Math.max(0.04, e.clientX / innerWidth)), y: Math.min(0.93, Math.max(0.07, e.clientY / innerHeight)) };
      this.layout();
    } else if (p.type === 'stick') {
      let dx = e.clientX - p.x, dy = e.clientY - p.y; const d = Math.hypot(dx, dy);
      if (d > p.r) { dx *= p.r / d; dy *= p.r / d; }
      this.move.x = dx / p.r; this.move.y = dy / p.r;
      this.knob.style.transform = `translate(${dx}px, ${dy}px)`;
    } else {
      // палец на кнопке тоже вращает камеру: можно бежать и осматриваться
      this.look.x += e.clientX - p.x; this.look.y += e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
    }
  }
  up(e) {
    const p = this.pointers.get(e.pointerId);
    if (!p) return;
    this.pointers.delete(e.pointerId);
    if (p.type === 'button') { this.held[p.id] = false; this.buttons[p.id]?.classList.remove('on'); }
    if (p.type === 'stick') { this.move.x = this.move.y = 0; this.knob.style.transform = ''; this.layout(); }
    if (p.type === 'edit') this.onLayoutChange?.(p.id);
  }

  // снимок ввода за кадр; одиночные нажатия забираются один раз
  read() {
    const k = this.keys;
    let x = this.move.x + (k.KeyD ? 1 : 0) - (k.KeyA ? 1 : 0), y = this.move.y + (k.KeyS ? 1 : 0) - (k.KeyW ? 1 : 0);
    const m = Math.hypot(x, y);
    if (m > 1) { x /= m; y /= m; }
    const taps = this.taps; this.taps = {};
    const lx = this.look.x + ((k.ArrowRight ? 1 : 0) - (k.ArrowLeft ? 1 : 0)) * 9, ly = this.look.y + ((k.ArrowDown ? 1 : 0) - (k.ArrowUp ? 1 : 0)) * 6;
    this.look.x = this.look.y = 0;
    return { x, y, lookX: lx, lookY: ly, taps, held: { action: this.held.action || k.KeyE, attack: this.held.attack || k.KeyF, run: this.held.run || k.ShiftLeft, crouch: this.held.crouch || k.KeyC, item: this.held.item || k.KeyQ, skill: this.held.action || k.Space } };
  }
}

// Коллизии, видимость и поиск пути по сетке.
export class Grid {
  constructor(map) {
    this.W = map.W; this.H = map.H;
    this.solid = map.solid.slice();
    this.pallet = new Uint8Array(this.W * this.H); // 1 = упавшая доска
    const n = this.W * this.H;
    this.g = new Float32Array(n); this.from = new Int32Array(n); this.seen = new Uint32Array(n); this.closed = new Uint32Array(n); this.stamp = 0;
  }
  inside(x, y) { return x >= 0 && y >= 0 && x < this.W && y < this.H; }
  wall(x, y) { return !this.inside(x, y) || this.solid[y * this.W + x] !== 0; }
  blocked(x, y) { return this.wall(x, y) || this.pallet[y * this.W + x] !== 0; }

  // Смещает круг радиуса r, скользя вдоль препятствий. pos = {x, y}.
  move(pos, dx, dy, r) {
    const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / 0.2));
    for (let s = 0; s < steps; s++) {
      pos.x += dx / steps; pos.y += dy / steps;
      this.pushOut(pos, r);
    }
  }
  pushOut(pos, r) {
    const cx = Math.floor(pos.x), cy = Math.floor(pos.y);
    for (let y = cy - 1; y <= cy + 1; y++) for (let x = cx - 1; x <= cx + 1; x++) {
      if (!this.blocked(x, y)) continue;
      const nx = Math.max(x, Math.min(pos.x, x + 1)), ny = Math.max(y, Math.min(pos.y, y + 1));
      const ex = pos.x - nx, ey = pos.y - ny, d = Math.hypot(ex, ey);
      if (d >= r) continue;
      if (d > 1e-5) { pos.x = nx + (ex / d) * r; pos.y = ny + (ey / d) * r; } else {
        // центр внутри клетки: выталкиваем к ближайшей свободной стороне
        const sides = [[x - r, pos.y, pos.x - x, x - 1, y], [x + 1 + r, pos.y, x + 1 - pos.x, x + 1, y], [pos.x, y - r, pos.y - y, x, y - 1], [pos.x, y + 1 + r, y + 1 - pos.y, x, y + 1]]
          .filter((c) => !this.blocked(c[3], c[4])).sort((a, b) => a[2] - b[2]);
        if (sides.length) { pos.x = sides[0][0]; pos.y = sides[0][1]; }
      }
    }
  }
  // Свободна ли прямая (окна и мебель пониже взгляд не закрывают).
  sight(ax, ay, bx, by) {
    const d = Math.hypot(bx - ax, by - ay), n = Math.ceil(d / 0.3);
    for (let i = 1; i < n; i++) {
      const x = Math.floor(ax + ((bx - ax) * i) / n), y = Math.floor(ay + ((by - ay) * i) / n);
      const v = this.inside(x, y) ? this.solid[y * this.W + x] : 1;
      if (v === 1 || v === 3) return false;
    }
    return true;
  }
  walkLine(ax, ay, bx, by, r) {
    const d = Math.hypot(bx - ax, by - ay), n = Math.ceil(d / 0.25);
    const px = d ? (-(by - ay) / d) * r : 0, py = d ? ((bx - ax) / d) * r : 0;
    for (let i = 0; i <= n; i++) {
      const x = ax + ((bx - ax) * i) / (n || 1), y = ay + ((by - ay) * i) / (n || 1);
      if (this.blocked(Math.floor(x + px), Math.floor(y + py)) || this.blocked(Math.floor(x - px), Math.floor(y - py))) return false;
    }
    return true;
  }
  nearestFree(x, y) {
    let cx = Math.floor(x), cy = Math.floor(y);
    if (!this.wall(cx, cy)) return [cx, cy];
    for (let r = 1; r < 6; r++) {
      let best = null, bd = 1e9;
      for (let j = -r; j <= r; j++) for (let i = -r; i <= r; i++) {
        if (this.wall(cx + i, cy + j)) continue;
        const d = (cx + i + 0.5 - x) ** 2 + (cy + j + 0.5 - y) ** 2;
        if (d < bd) { bd = d; best = [cx + i, cy + j]; }
      }
      if (best) return best;
    }
    return [cx, cy];
  }
  // A*. Упавшие доски проходимы с большой ценой: их перелезают или ломают.
  path(ax, ay, bx, by, palletCost = 8) {
    const W = this.W, [sx, sy] = this.nearestFree(ax, ay), [tx, ty] = this.nearestFree(bx, by);
    const start = sy * W + sx, goal = ty * W + tx;
    const stamp = ++this.stamp;
    const heap = [], h = (i) => Math.hypot((i % W) - tx, ((i / W) | 0) - ty);
    const push = (i, f) => {
      let k = heap.length; heap.push([f, i]);
      while (k) { const p = (k - 1) >> 1; if (heap[p][0] <= f) break; heap[k] = heap[p]; k = p; }
      heap[k] = [f, i];
    };
    const pop = () => {
      const top = heap[0], last = heap.pop();
      if (heap.length) {
        let k = 0;
        for (;;) {
          let c = 2 * k + 1; if (c >= heap.length) break;
          if (c + 1 < heap.length && heap[c + 1][0] < heap[c][0]) c++;
          if (heap[c][0] >= last[0]) break;
          heap[k] = heap[c]; k = c;
        }
        heap[k] = last;
      }
      return top[1];
    };
    this.g[start] = 0; this.seen[start] = stamp; this.from[start] = -1; push(start, h(start));
    while (heap.length) {
      const i = pop();
      if (i === goal) break;
      if (this.closed[i] === stamp) continue;
      this.closed[i] = stamp;
      const x = i % W, y = (i / W) | 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        if (!dx && !dy) continue;
        const nx = x + dx, ny = y + dy;
        if (this.wall(nx, ny)) continue;
        if (dx && dy && (this.blocked(x + dx, y) || this.blocked(x, y + dy) || this.pallet[ny * W + nx])) continue;
        const j = ny * W + nx;
        const g = this.g[i] + (dx && dy ? 1.414 : 1) + (this.pallet[j] ? palletCost : 0);
        if (this.seen[j] !== stamp || g < this.g[j]) { this.seen[j] = stamp; this.g[j] = g; this.from[j] = i; push(j, g + h(j)); }
      }
    }
    if (this.seen[goal] !== stamp) return null;
    const out = [];
    for (let i = goal; i !== -1; i = this.from[i]) out.push({ x: (i % W) + 0.5, y: ((i / W) | 0) + 0.5 });
    return out.reverse();
  }
}

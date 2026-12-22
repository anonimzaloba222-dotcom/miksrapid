// Карта: викторианский особняк с садом. Клетка = 1 м.
export const W = 52, H = 40;
export const T = { YARD: 0, WOOD: 1, MARBLE: 2, COBBLE: 3 };

export function buildMap() {
  const floor = new Uint8Array(W * H);
  const solid = new Uint8Array(W * H); // 0 пусто, 1 стена, 2 окно, 3 ограда, 4 мебель
  const furniture = [];
  const set = (x, y, v) => { solid[y * W + x] = v; };
  const fill = (x0, y0, x1, y1, t) => { for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) floor[y * W + x] = t; };
  const hline = (y, x0, x1, v = 1) => { for (let x = x0; x <= x1; x++) set(x, y, v); };
  const vline = (x, y0, y1, v = 1) => { for (let y = y0; y <= y1; y++) set(x, y, v); };
  const open = (x0, y0, x1, y1) => { for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) set(x, y, 0); };

  // сад и ограда
  hline(0, 0, W - 1, 3); hline(H - 1, 0, W - 1, 3); vline(0, 0, H - 1, 3); vline(W - 1, 0, H - 1, 3);
  fill(24, 1, 27, 38, T.COBBLE); fill(1, 18, 50, 21, T.COBBLE);

  // особняк
  fill(10, 8, 41, 31, T.WOOD);
  fill(21, 8, 30, 31, T.MARBLE);
  hline(8, 10, 41); hline(31, 10, 41); vline(10, 8, 31); vline(41, 8, 31);
  // внутренние стены
  vline(20, 8, 31); vline(31, 8, 31);
  hline(19, 10, 20); hline(19, 31, 41);
  // двери наружу
  open(24, 8, 27, 8); open(24, 31, 27, 31);
  open(10, 13, 10, 14); open(10, 25, 10, 26); open(41, 13, 41, 14); open(41, 25, 41, 26);
  // двери внутри
  open(20, 11, 20, 12); open(20, 27, 20, 28); open(31, 11, 31, 12); open(31, 27, 31, 28);
  open(14, 19, 15, 19); open(36, 19, 37, 19);
  // окна
  for (const x of [13, 14, 17, 18, 33, 34, 37, 38]) { set(x, 8, 2); set(x, 31, 2); }
  for (const y of [10, 11, 16, 17, 22, 23, 28, 29]) { set(10, y, 2); set(41, y, 2); }

  const put = (type, x, y, w = 1, h = 1) => {
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) set(x + i, y + j, 4);
    furniture.push({ type, x, y, w, h });
  };
  // библиотека
  put('shelf', 13, 11, 4, 1); put('shelf', 13, 15, 4, 1); put('desk', 11, 9, 2, 1);
  // столовая
  put('table', 34, 12, 4, 3); put('fireplace', 39, 9, 2, 1);
  // гостиная
  put('sofa', 13, 23, 3, 1); put('fireplace', 11, 30, 2, 1); put('piano', 16, 27, 2, 2);
  // спальня
  put('bed', 36, 27, 3, 3); put('wardrobe', 33, 21, 2, 1); put('desk', 39, 20, 2, 1);
  // холл
  put('stairs', 23, 14, 6, 3); put('clock', 21, 21, 1, 1); put('pillar', 23, 23); put('pillar', 28, 23);
  // сад
  put('fountain', 24, 3, 4, 2);
  for (const [x, y] of [[5, 5], [8, 12], [4, 27], [7, 34], [15, 4], [37, 4], [46, 7], [44, 15], [47, 29], [43, 35], [16, 35], [34, 36]]) put('tree', x, y);
  for (const [x, y, w, h] of [[3, 14, 4, 1], [45, 23, 4, 1], [15, 36, 1, 2], [36, 1, 1, 3], [6, 20, 1, 1], [45, 19, 1, 1]]) put('hedge', x, y, w, h);
  for (const [x, y] of [[18, 3], [19, 3], [19, 5], [31, 34], [32, 36]]) put('grave', x, y);

  return {
    W, H, floor, solid, furniture,
    generators: [[4, 9], [47, 11], [4, 33], [47, 33], [18, 22], [33, 17]].map(([x, y]) => ({ x, y })),
    // доска стоит в проёме из двух клеток
    pallets: [
      { x: 20, y: 11, dx: 0, dy: 1 }, { x: 31, y: 27, dx: 0, dy: 1 }, { x: 14, y: 19, dx: 1, dy: 0 },
      { x: 36, y: 19, dx: 1, dy: 0 }, { x: 10, y: 25, dx: 0, dy: 1 }, { x: 41, y: 13, dx: 0, dy: 1 },
      { x: 5, y: 14, dx: 0, dy: 1, len: 2, at: [7, 13] }, { x: 43, y: 23, dx: 0, dy: 1 },
    ].map((p) => (p.at ? { x: p.at[0], y: p.at[1], dx: p.dx, dy: p.dy } : p)),
    hooks: [[8, 4], [43, 5], [6, 24], [45, 27], [13, 33], [38, 34], [25, 27], [26, 11]].map(([x, y]) => ({ x, y })),
    chests: [[11, 17], [40, 30], [48, 3], [3, 37]].map(([x, y]) => ({ x, y })),
    gates: [{ x: 25, y: 1, ex: 0, ey: -1 }, { x: 25, y: 38, ex: 0, ey: 1 }],
    lamps: [[11, 12], [18, 9], [33, 9], [40, 17], [18, 30], [11, 21], [33, 30], [40, 22], [22, 10], [29, 10], [22, 29], [29, 29],
      [23, 6], [28, 6], [23, 33], [28, 33], [8, 19], [43, 19]].map(([x, y]) => ({ x, y })),
    survivorSpawns: [[3, 3], [48, 36], [48, 2], [3, 35]],
    killerSpawn: [26, 19],
  };
}

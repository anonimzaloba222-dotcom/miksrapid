// Coarse height grid of what is underfoot, built from the meshes, to pick footstep sounds.
const CELL = 0.3;
export function buildSurfaceMap(meshes, order) {
  const map = new Map();
  const put = (x, y, z, kind) => {
    const key = Math.floor(x / CELL) + ',' + Math.floor(z / CELL);
    let l = map.get(key);
    if (!l) map.set(key, l = []);
    if (!l.some(e => e.kind === kind && Math.abs(e.y - y) < 0.1)) l.push({ y, kind });
  };
  const kindOf = layer => {
    const n = order[layer] || '';
    if (n.startsWith('wood') || n === 'cardboard') return 'wood';
    if (n === 'rubble' || n === 'dirt' || n === 'ground_exterior' || n === 'charred') return 'grit';
    if (n === 'paper_litter' || n.startsWith('fabric') || n === 'plastic') return 'litter';
    if (n.includes('metal')) return 'metal';
    return 'concrete';
  };
  for (const [name, m] of Object.entries(meshes)) {
    if (name === 'decal') continue;
    const d = m.data, s = m.stride;
    for (let i = 0; i + 2 < m.count; i += 3) {
      const a = i * s, b = a + s, c = b + s;
      if (Math.abs(d[a + 4]) < 0.6) continue;
      const kind = name === 'glass' ? 'glass' : kindOf(Math.round(d[a + 10]));
      const ux = d[b] - d[a], uz = d[b + 2] - d[a + 2], vx = d[c] - d[a], vz = d[c + 2] - d[a + 2];
      const n = Math.min(40, Math.max(1, Math.ceil(Math.max(Math.hypot(ux, uz), Math.hypot(vx, vz)) / CELL)));
      for (let p = 0; p <= n; p++) for (let q = 0; q <= n - p; q++) {
        const u = p / n, v = q / n;
        put(d[a] + ux * u + vx * v, d[a + 1] + (d[b + 1] - d[a + 1]) * u + (d[c + 1] - d[a + 1]) * v, d[a + 2] + uz * u + vz * v, kind);
      }
    }
  }
  const rank = { glass: 5, litter: 4, grit: 3, metal: 2, wood: 1, concrete: 0 };
  return (x, y, z) => {
    let best = 'concrete', r = -1;
    for (const e of map.get(Math.floor(x / CELL) + ',' + Math.floor(z / CELL)) || [])
      if (Math.abs(e.y - y) < 0.2 && rank[e.kind] > r) { best = e.kind; r = rank[e.kind]; }
    return best;
  };
}

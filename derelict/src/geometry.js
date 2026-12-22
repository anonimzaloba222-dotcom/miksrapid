// Indexes a triangle list and splits it into grid cells so the renderer can skip what is off screen and draw
// near cells first. Changes nothing on screen: same triangles, same attributes.
const CELL = 6;

export function buildChunks(data, count, stride) {
  // far scenery is grouped coarsely: it is cheap, and many tiny draw calls are not
  const cellOf = (x, k) => { const c = Math.floor(x / CELL); return Math.abs(x) > 30 ? (k === 1 ? 0 : 100 + Math.sign(c)) : c; };
  const bits = new Uint32Array(data.buffer, data.byteOffset, count * stride);
  const cells = new Map();
  for (let t = 0; t < count; t += 3) {
    const a = t * stride, b = a + stride, c = b + stride;
    const key = [0, 1, 2].map(k => cellOf((data[a + k] + data[b + k] + data[c + k]) / 3, k)).join();
    let list = cells.get(key);
    if (!list) cells.set(key, list = []);
    list.push(t);
  }
  let size = 1;
  while (size < count * 2) size *= 2;
  const table = new Int32Array(size).fill(-1);
  const source = new Int32Array(count);            // unique vertex -> a source vertex
  const indices = new Uint32Array(count);
  const chunks = [];
  let unique = 0, at = 0;
  for (const list of cells.values()) {
    const chunk = { first: at, count: list.length * 3, min: [1e9, 1e9, 1e9], max: [-1e9, -1e9, -1e9] };
    for (const t of list) {
      for (let v = t; v < t + 3; v++) {
        const o = v * stride;
        for (let k = 0; k < 3; k++) {
          chunk.min[k] = Math.min(chunk.min[k], data[o + k]);
          chunk.max[k] = Math.max(chunk.max[k], data[o + k]);
        }
        let h = 2166136261;
        for (let k = 0; k < stride; k++) h = Math.imul(h ^ bits[o + k], 16777619);
        h = (h ^ (h >>> 15)) & (size - 1);
        for (;;) {
          const u = table[h];
          if (u < 0) { table[h] = unique; source[unique] = v; indices[at++] = unique++; break; }
          const p = source[u] * stride;
          let k = 0;
          while (k < stride && bits[p + k] === bits[o + k]) k++;
          if (k === stride) { indices[at++] = u; break; }
          h = (h + 1) & (size - 1);
        }
      }
    }
    chunks.push(chunk);
  }
  const vertices = new Float32Array(unique * stride);
  for (let u = 0; u < unique; u++) vertices.set(data.subarray(source[u] * stride, (source[u] + 1) * stride), u * stride);
  return { vertices, indices, chunks, unique };
}

// chunks inside the view frustum, nearest first
export function visibleChunks(chunks, m, eye) {
  const planes = [[0, 1], [0, -1], [1, 1], [1, -1], [2, 1]].map(([row, sign]) =>
    [0, 1, 2, 3].map(c => m[c * 4 + 3] + sign * m[c * 4 + row]));
  const out = [];
  for (const c of chunks) {
    if (planes.some(p => p[0] * (p[0] > 0 ? c.max[0] : c.min[0]) + p[1] * (p[1] > 0 ? c.max[1] : c.min[1])
      + p[2] * (p[2] > 0 ? c.max[2] : c.min[2]) + p[3] < 0)) continue;
    let d = 0;
    for (let k = 0; k < 3; k++) d += Math.max(c.min[k] - eye[k], 0, eye[k] - c.max[k]) ** 2;
    c.dist = d;
    out.push(c);
  }
  return out.sort((a, b) => a.dist - b.dist);
}

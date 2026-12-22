// A small GLB reader: node tree, skin, triangle primitives, materials, images and animation samplers.
const TYPES = { 5120: Int8Array, 5121: Uint8Array, 5122: Int16Array, 5123: Uint16Array, 5125: Uint32Array, 5126: Float32Array };
const SIZE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
const NORM = { 5120: 127, 5121: 255, 5122: 32767, 5123: 65535 };

export function parseGlb(buffer) {
  const head = new DataView(buffer);
  if (head.getUint32(0, true) !== 0x46546c67) throw new Error('not a GLB file');
  const jsonLength = head.getUint32(12, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, jsonLength)));
  const bin = 28 + jsonLength;

  const view = i => {
    const v = json.bufferViews[i];
    return new Uint8Array(buffer, bin + (v.byteOffset || 0), v.byteLength);
  };
  // tightly packed copy of an accessor; normalised integers become floats
  const accessor = i => {
    const a = json.accessors[i], n = SIZE[a.type], T = TYPES[a.componentType], B = T.BYTES_PER_ELEMENT;
    const out = new T(a.count * n);
    const read = (vi, offset, count, stride, into) => {
      const bytes = view(vi), packed = n * B;
      const dst = new Uint8Array(into.buffer);
      if (!stride || stride === packed) dst.set(bytes.subarray(offset, offset + count * packed));
      else for (let k = 0; k < count; k++) dst.set(bytes.subarray(offset + k * stride, offset + k * stride + packed), k * packed);
    };
    if (a.bufferView !== undefined) read(a.bufferView, a.byteOffset || 0, a.count, json.bufferViews[a.bufferView].byteStride, out);
    if (a.sparse) {
      const s = a.sparse, I = TYPES[s.indices.componentType];
      const idx = new I(view(s.indices.bufferView).slice(s.indices.byteOffset || 0, (s.indices.byteOffset || 0) + s.count * I.BYTES_PER_ELEMENT).buffer);
      const val = new T(s.count * n);
      read(s.values.bufferView, s.values.byteOffset || 0, s.count, 0, val);
      for (let k = 0; k < s.count; k++) out.set(val.subarray(k * n, k * n + n), idx[k] * n);
    }
    return a.normalized && NORM[a.componentType] ? Float32Array.from(out, x => x / NORM[a.componentType]) : out;
  };

  const nodes = (json.nodes || []).map((n, i) => ({
    name: n.name || `node${i}`, parent: -1, mesh: n.mesh, skin: n.skin, children: n.children || [],
    t: n.translation || [0, 0, 0], r: n.rotation || [0, 0, 0, 1], s: n.scale || [1, 1, 1],
  }));
  nodes.forEach((n, i) => n.children.forEach(c => { nodes[c].parent = i; }));
  const order = [];   // parents before children
  const visit = i => { order.push(i); nodes[i].children.forEach(visit); };
  nodes.forEach((n, i) => { if (n.parent < 0) visit(i); });
  return { json, nodes, order, view, accessor };
}

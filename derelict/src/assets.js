import { buildChunks } from './geometry.js';
// Loads the asset set described by manifest.json (see CONTRACT.md) and uploads it to the GPU.
// Images are decoded and uploaded a few at a time, and shrunk on the way in for small devices.
const RAW = { colorSpaceConversion: 'none', premultiplyAlpha: 'none' };

// halve an RGB9_E5 image in linear light
export function halveRgb9e5(src, w, h) {
  const nw = w >> 1, nh = h >> 1, dst = new Uint32Array(nw * nh);
  const scale = Float64Array.from({ length: 32 }, (_, e) => Math.pow(2, e - 15 - 9));
  for (let y = 0; y < nh; y++) {
    for (let x = 0; x < nw; x++) {
      let r = 0, g = 0, b = 0;
      for (let k = 0; k < 4; k++) {
        const v = src[(y * 2 + (k >> 1)) * w + x * 2 + (k & 1)], s = scale[v >>> 27];
        r += (v & 511) * s; g += ((v >>> 9) & 511) * s; b += ((v >>> 18) & 511) * s;
      }
      r /= 4; g /= 4; b /= 4;
      const max = Math.max(r, g, b);
      if (max <= 0) continue;
      let e = Math.min(16, Math.max(-15, Math.floor(Math.log2(max)) + 1));
      let s = Math.pow(2, e - 9);
      if (Math.round(max / s) > 511) { e++; s *= 2; }
      dst[y * nw + x] = (Math.min(511, Math.round(r / s)) | (Math.min(511, Math.round(g / s)) << 9) |
        (Math.min(511, Math.round(b / s)) << 18) | ((e + 15) << 27)) >>> 0;
    }
  }
  return dst;
}

export async function loadAssets(gl, base, progress, limits) {
  if (!base.endsWith('/')) base += '/';
  const fetchOk = async f => {
    const r = await fetch(base + f);
    if (!r.ok) throw new Error(`cannot load ${base + f} (${r.status})`);
    return r;
  };
  const M = await (await fetchOk('manifest.json')).json();
  const stride = M.stride || 14;
  const maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
  const meshNames = ['opaque', 'cutout', 'decal', 'glass'];
  const probeList = (M.probes || []).slice(0, 6);
  const total = meshNames.length + M.layers * 3 + 2 + probeList.length;
  let done = 0;
  const tick = () => progress(++done / total);

  const bin = async f => {
    let buf = await (await fetchOk(f)).arrayBuffer();
    const head = new Uint8Array(buf, 0, Math.min(2, buf.byteLength));
    if (head[0] === 0x1f && head[1] === 0x8b) {
      buf = await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    }
    return buf;
  };
  const image = async (f, opts) => createImageBitmap(await (await fetchOk(f)).blob(), { ...RAW, ...opts });
  const shrink = async (bmp, w, h, premultiply = 'none') => {
    if (bmp.width === w && bmp.height === h) return bmp;
    let out = await createImageBitmap(bmp, { colorSpaceConversion: 'none', premultiplyAlpha: premultiply, resizeWidth: w, resizeHeight: h, resizeQuality: 'high' });
    if (out.width !== w) {   // browsers that ignore the resize options
      out.close();
      const c = document.createElement('canvas');
      c.width = w; c.height = h;
      c.getContext('2d').drawImage(bmp, 0, 0, w, h);
      out = await createImageBitmap(c, { colorSpaceConversion: 'none', premultiplyAlpha: premultiply });
    }
    bmp.close();
    return out;
  };

  const aniso = gl.getExtension('EXT_texture_filter_anisotropic');
  const setAniso = (kind, n) => aniso && gl.texParameterf(kind, aniso.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(n, gl.getParameter(aniso.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));

  // meshes
  const meshes = {};
  for (const name of meshNames) {
    const m = M.meshes[name];
    if (m && m.count > 0) {
      const data = new Float32Array(await bin(m.file));
      if (data.length < m.count * stride) throw new Error(`mesh ${name} is truncated`);
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      const vbo = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
      const indexed = name === 'opaque' || name === 'cutout' ? buildChunks(data, m.count, stride) : null;
      gl.bufferData(gl.ARRAY_BUFFER, indexed ? indexed.vertices : data, gl.STATIC_DRAW);
      if (indexed) {
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indexed.indices, gl.STATIC_DRAW);
      }
      [[0, 3, 0], [1, 3, 3], [2, 2, 6], [3, 2, 8], [4, 1, 10], [5, 3, 11]].forEach(([loc, size, off]) => {
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, gl.FLOAT, false, stride * 4, off * 4);
      });
      meshes[name] = { vao, count: m.count, data, stride, chunks: indexed?.chunks, unique: indexed?.unique };
    }
    tick();
  }
  gl.bindVertexArray(null);

  // material texture arrays, one file per layer
  const arrays = [];
  for (const key of ['albedo', 'normal', 'orm']) {
    const files = M[key];
    if (!Array.isArray(files) || files.length < M.layers) throw new Error(`manifest "${key}" must list ${M.layers} images`);
    let tex = null, S = 0;
    for (let at = 0; at < M.layers; at += limits.parallel) {
      const batch = files.slice(at, Math.min(M.layers, at + limits.parallel));
      const bitmaps = await Promise.all(batch.map(f => image(f)));
      for (let i = 0; i < bitmaps.length; i++) {
        if (!tex) {
          S = Math.min(bitmaps[i].width, limits.texSize, maxTex);
          tex = gl.createTexture();
          gl.bindTexture(gl.TEXTURE_2D_ARRAY, tex);
          gl.texStorage3D(gl.TEXTURE_2D_ARRAY, Math.floor(Math.log2(S)) + 1, key === 'albedo' ? gl.SRGB8_ALPHA8 : gl.RGBA8, S, S, M.layers);
        }
        const bmp = await shrink(bitmaps[i], S, S);
        gl.bindTexture(gl.TEXTURE_2D_ARRAY, tex);
        gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, at + i, S, S, 1, gl.RGBA, gl.UNSIGNED_BYTE, bmp);
        bmp.close();
        tick();
      }
    }
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, tex);
    gl.generateMipmap(gl.TEXTURE_2D_ARRAY);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_WRAP_T, gl.REPEAT);
    setAniso(gl.TEXTURE_2D_ARRAY, limits.aniso);
    arrays.push(tex);
  }

  // decals
  let decalImg = await image(M.decals, { premultiplyAlpha: 'premultiply' });
  const dLimit = Math.min(maxTex, limits.decalSize);
  if (decalImg.width > dLimit) decalImg = await shrink(decalImg, dLimit, Math.round(decalImg.height * dLimit / decalImg.width), 'premultiply');
  const decals = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, decals);
  gl.texStorage2D(gl.TEXTURE_2D, Math.floor(Math.log2(Math.max(decalImg.width, decalImg.height))) + 1, gl.SRGB8_ALPHA8, decalImg.width, decalImg.height);
  gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, decalImg);
  decalImg.close();
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  setAniso(gl.TEXTURE_2D, limits.aniso);
  tick();

  // lightmap (RGB9_E5, filterable)
  let { width: lw, height: lh } = M.lightmap;
  let lmData = new Uint32Array(await bin(M.lightmap.file));
  if (lmData.length < lw * lh) throw new Error('lightmap is truncated');
  while (Math.max(lw, lh) > Math.min(maxTex, limits.lightmapSize)) { lmData = halveRgb9e5(lmData, lw, lh); lw >>= 1; lh >>= 1; }
  const lightmap = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, lightmap);
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGB9_E5, lw, lh);
  gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, lw, lh, gl.RGB, gl.UNSIGNED_INT_5_9_9_9_REV, lmData);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  lmData = null;
  tick();

  // probe radiance sources (prefiltered later by the renderer)
  const probes = [];
  for (const p of probeList) {
    const data = new Uint32Array(await bin(p.file));
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGB9_E5, p.width, p.height);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, p.width, p.height, gl.RGB, gl.UNSIGNED_INT_5_9_9_9_REV, data);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    probes.push({ ...p, source: t });
    tick();
  }

  return { manifest: M, meshes, albedo: arrays[0], normal: arrays[1], orm: arrays[2], decals, lightmap, probes };
}

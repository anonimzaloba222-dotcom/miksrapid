// WebGL2 helpers: programs with named uniforms, textures, render targets.
export function createProgram(gl, vs, fs, defines = {}, label = '') {
  const head = '#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2D;\n' +
    'precision highp sampler2DArray;\nprecision highp sampler2DShadow;\nprecision highp sampler3D;\n' +
    Object.entries(defines).map(([k, v]) => `#define ${k} ${v}\n`).join('');
  const compile = (type, src) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, head + src);
    gl.compileShader(s);
    return s;
  };
  const v = compile(gl.VERTEX_SHADER, vs), f = compile(gl.FRAGMENT_SHADER, fs);
  const p = gl.createProgram();
  gl.attachShader(p, v); gl.attachShader(p, f); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
    const log = [gl.getShaderInfoLog(v), gl.getShaderInfoLog(f), gl.getProgramInfoLog(p)].join('\n');
    throw new Error(`shader ${label}: ${log}`);
  }
  gl.deleteShader(v); gl.deleteShader(f);
  const uniforms = new Map();
  const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
  for (let i = 0; i < n; i++) {
    const info = gl.getActiveUniform(p, i);
    uniforms.set(info.name.replace(/\[0\]$/, ''), { loc: gl.getUniformLocation(p, info.name), type: info.type });
  }
  return {
    program: p,
    use() { gl.useProgram(p); return this; },
    set(values) {
      for (const k in values) {
        const u = uniforms.get(k);
        if (!u) continue;
        const x = values[k], l = u.loc;
        switch (u.type) {
          case gl.FLOAT: typeof x === 'number' ? gl.uniform1f(l, x) : gl.uniform1fv(l, x); break;
          case gl.FLOAT_VEC2: gl.uniform2fv(l, x); break;
          case gl.FLOAT_VEC3: gl.uniform3fv(l, x); break;
          case gl.FLOAT_VEC4: gl.uniform4fv(l, x); break;
          case gl.FLOAT_MAT4: gl.uniformMatrix4fv(l, false, x); break;
          default: typeof x === 'number' || typeof x === 'boolean' ? gl.uniform1i(l, x) : gl.uniform1iv(l, x);
        }
      }
      return this;
    },
  };
}

export function texture(gl, { w, h, internal, filter = gl.LINEAR, wrap = gl.CLAMP_TO_EDGE, levels = 1 }) {
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texStorage2D(gl.TEXTURE_2D, levels, internal, w, h);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, levels > 1 ? gl.LINEAR_MIPMAP_NEAREST : filter);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
  return t;
}

export function framebuffer(gl, color, depth = null) {
  const f = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, f);
  if (color) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, color, 0);
  else { gl.drawBuffers([gl.NONE]); gl.readBuffer(gl.NONE); }
  if (depth) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, depth, 0);
  const status = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
  if (status !== gl.FRAMEBUFFER_COMPLETE) throw new Error('framebuffer incomplete 0x' + status.toString(16));
  return f;
}

export function target(gl, w, h, { internal = gl.RGBA16F, filter = gl.LINEAR, levels = 1 } = {}) {
  const tex = texture(gl, { w, h, internal, filter, levels });
  return { tex, fb: framebuffer(gl, tex), w, h };
}
export function disposeTarget(gl, t) { if (t) { gl.deleteFramebuffer(t.fb); gl.deleteTexture(t.tex); } }

export function bindTex(gl, unit, tex, kind = gl.TEXTURE_2D, sampler = null) {
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(kind, tex);
  gl.bindSampler(unit, sampler);
}

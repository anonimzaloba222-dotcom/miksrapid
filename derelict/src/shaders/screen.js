// Screen-space passes: probe prefilter, AO, volumetrics, composite, motes, TAA, bloom, exposure, final.
import { COMMON, SKY, SHADOW_UNIFORMS } from './common.js';

export const PREFILTER_FS = `
${COMMON}
in vec2 vUv;
uniform sampler2D uSrc;
uniform float uRough, uDiffuse;
out vec4 outColor;
vec3 dirFromUv(vec2 uv){ float th = uv.y * PI, ph = (uv.x - 0.5) * 2.0 * PI; return vec3(sin(th) * cos(ph), cos(th), sin(th) * sin(ph)); }
void main(){
  vec3 N = dirFromUv(vUv);
  vec3 up = abs(N.y) < 0.95 ? vec3(0,1,0) : vec3(1,0,0);
  vec3 T = normalize(cross(up, N)), B = cross(N, T);
  if (uDiffuse > 0.5) {
    // irradiance / PI by brute force over a coarse latitude-longitude grid
    vec3 sum = vec3(0.0); float ws = 0.0;
    for (int y = 0; y < 24; y++) for (int x = 0; x < 48; x++) {
      vec2 uv = (vec2(x, y) + 0.5) / vec2(48.0, 24.0);
      float w = max(dot(N, dirFromUv(uv)), 0.0) * sin(uv.y * PI);
      if (w <= 0.0) continue;
      vec3 c = vec3(0.0);
      for (int k = 0; k < 4; k++) c += textureLod(uSrc, uv + (vec2(k & 1, k >> 1) - 0.5) * 0.5 / vec2(48.0, 24.0), 0.0).rgb;
      sum += c * 0.25 * w; ws += w;
    }
    outColor = vec4(sum / ws, 1.0);
    return;
  }
  if (uRough <= 0.0) { outColor = vec4(textureLod(uSrc, vUv, 0.0).rgb, 1.0); return; }
  float a = uRough * uRough; vec3 sum = vec3(0.0); float ws = 0.0;
  const int S = PREFILTER_SAMPLES;
  float rot = hash12(gl_FragCoord.xy) * 0.15;
  for (int i = 0; i < S; i++) {
    float u1 = (float(i) + 0.5) / float(S), u2 = fract(float(i) * 0.618034 + rot);
    float ct = sqrt((1.0 - u1) / (1.0 + (a * a - 1.0) * u1)), st = sqrt(1.0 - ct * ct), ph = 2.0 * PI * u2;
    vec3 H = T * (st * cos(ph)) + B * (st * sin(ph)) + N * ct;
    vec3 L = 2.0 * dot(N, H) * H - N;
    float nl = dot(N, L);
    if (nl <= 0.0) continue;
    sum += min(textureLod(uSrc, equirectUv(L), 0.0).rgb, vec3(60.0)) * nl; ws += nl;
  }
  outColor = vec4(sum / max(ws, 1e-4), 1.0);
}`;

const LINEARIZE = `
uniform sampler2D uDepth;
uniform float uNear, uFar;
float linDepth(float d){ return 2.0 * uNear * uFar / (uFar + uNear - (d * 2.0 - 1.0) * (uFar - uNear)); }
`;

export const AO_FS = `
${COMMON}
${LINEARIZE}
in vec2 vUv;
uniform vec2 uProjScale;   // tan(half fov x), tan(half fov y)
uniform float uFrame;
out vec4 outColor;
vec3 viewPos(vec2 uv){ float z = linDepth(textureLod(uDepth, uv, 0.0).r); return vec3((uv * 2.0 - 1.0) * uProjScale * z, -z); }
void main(){
  vec3 P = viewPos(vUv);
  float z = -P.z;
  if (z > 60.0) { outColor = vec4(1.0, z, 0.0, 1.0); return; }
  vec2 px = 1.0 / vec2(textureSize(uDepth, 0));
  vec3 l = P - viewPos(vUv - vec2(px.x, 0)), r = viewPos(vUv + vec2(px.x, 0)) - P;
  vec3 b = P - viewPos(vUv - vec2(0, px.y)), t = viewPos(vUv + vec2(0, px.y)) - P;
  vec3 N = normalize(cross(abs(l.z) < abs(r.z) ? l : r, abs(b.z) < abs(t.z) ? b : t));
  float radius = 0.55;
  float rUv = min(radius / (z * uProjScale.y * 2.0), 0.18);
  float phi = ign(gl_FragCoord.xy, uFrame) * 6.2831;
  float jit = ign(gl_FragCoord.yx + 17.0, uFrame);
  float occ = 0.0;
  for (int i = 0; i < AO_SAMPLES; i++) {
    float rr = (float(i) + jit) / float(AO_SAMPLES);
    float a = float(i) * 2.39996 + phi;
    vec2 o = vec2(cos(a) * uProjScale.y / uProjScale.x, sin(a)) * rr * rr * rUv + vec2(cos(a), sin(a)) * px * 2.0;
    vec3 v = viewPos(vUv + o) - P;
    float d2 = dot(v, v);
    occ += max(dot(v, N) - 0.012 - 0.002 * z, 0.0) / (d2 + 0.02) * clamp(1.0 - d2 / (radius * radius), 0.0, 1.0);
  }
  outColor = vec4(clamp(1.0 - occ * 1.1 / float(AO_SAMPLES), 0.0, 1.0), z, 0.0, 1.0);
}`;

export const VOLUME_FS = `
${COMMON}
${SKY}
${SHADOW_UNIFORMS}
${LINEARIZE}
in vec2 vUv;
uniform mat4 uInvViewProj;
uniform vec3 uCamPos;
uniform float uFrame, uTime, uDensity;
uniform sampler3D uNoise;
uniform int uProbeCount;
uniform vec3 uProbeMin[6], uProbeMax[6];
uniform vec3 uAmbient;
out vec4 outColor;
float indoor(vec3 p){
  float m = 0.0;
  for (int i = 0; i < uProbeCount; i++) {
    vec3 d = min(p - uProbeMin[i], uProbeMax[i] - p);
    m = max(m, clamp(min(d.x, min(d.y, d.z)) * 1.5 + 0.6, 0.0, 1.0));
  }
  return m;
}
void main(){
  float depth = textureLod(uDepth, vUv, 0.0).r;
  vec4 q = uInvViewProj * vec4(vUv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0);
  vec3 d = q.xyz / q.w - uCamPos; float len = length(d); d /= len;
  float tmax = min(len, 24.0);
  float cs = dot(d, uSunDir);
  float g = 0.62;
  float phase = mix(1.0 / (4.0 * PI), (1.0 - g * g) / (4.0 * PI * pow(1.0 + g * g - 2.0 * g * cs, 1.5)), 0.7);
  float ds = tmax / float(VOL_STEPS);
  float t = ds * ign(gl_FragCoord.xy, uFrame);
  vec3 sum = vec3(0.0); float tr = 1.0;
  for (int i = 0; i < VOL_STEPS; i++, t += ds) {
    vec3 p = uCamPos + d * t;
    float n1 = textureLod(uNoise, p * 0.23 + vec3(uTime * 0.008, -uTime * 0.004, uTime * 0.006), 0.0).r;
    float n2 = textureLod(uNoise, p * 0.9 - vec3(uTime * 0.021, uTime * 0.011, 0.0), 0.0).r;
    float dens = uDensity * mix(0.12, 1.0, indoor(p)) * max(0.05, (n1 * 1.5 + n2 * 0.9 - 0.7) * 1.6);
    vec3 s = (uShadowMat * vec4(p, 1.0)).xyz * 0.5 + 0.5;
    float vis = 1.0;
    if (all(greaterThan(s.xy, vec2(0.0))) && all(lessThan(s.xy, vec2(1.0))) && s.z < 1.0) vis = textureLod(uShadow, vec3(s.xy, s.z - 0.02 / uShadowSize.z), 0.0);
    sum += tr * dens * ds * (uSunE * phase * vis * 1.6 + uAmbient * 0.22);
    tr *= exp(-dens * ds);
  }
  outColor = vec4(sum, tr);
}`;

export const COMPOSITE_FS = `
${LINEARIZE}
in vec2 vUv;
uniform sampler2D uColor, uAo, uVol;
uniform float uAoStrength;
out vec4 outColor;
void main(){
  vec4 c = texture(uColor, vUv);
  float z = linDepth(texelFetch(uDepth, ivec2(gl_FragCoord.xy), 0).r);
  ivec2 hs = textureSize(uVol, 0);
  vec2 hp = vUv * vec2(hs) - 0.5; ivec2 base = ivec2(floor(hp));
  float ao = 0.0, aw = 0.0; vec4 vol = vec4(0.0);
  for (int y = LO; y <= HI; y++) for (int x = LO; x <= HI; x++) {
    ivec2 q = clamp(base + ivec2(x, y), ivec2(0), hs - 1);
    vec2 d = vec2(q) - hp;
#ifdef NO_AO
    float w = exp(-dot(d, d) * 0.7) + 1e-4;
    ao += w;
#else
    vec2 a = texelFetch(uAo, q, 0).rg;
    float w = exp(-dot(d, d) * 0.7) * (1.0 / (1e-3 + abs(a.g - z) / (0.04 * z + 0.02) + 0.05));
    ao += a.r * w;
#endif
    aw += w;
    vol += texelFetch(uVol, q, 0) * w;
  }
  ao = pow(ao / aw, uAoStrength); vol /= aw;
  vec3 col = c.rgb * mix(1.0, ao, clamp(c.a, 0.0, 1.0));
  outColor = vec4(col * vol.a + vol.rgb, 1.0);
}`;

export const MOTES_VS = `
${COMMON}
uniform mat4 uViewProj;
uniform vec3 uCamPos, uSunDir, uSunE, uFwd;
uniform float uTime, uHeight;
uniform mat4 uShadowMat;
uniform highp sampler2DShadow uShadow;
out vec3 vCol; out float vDepth;
void main(){
  float id = float(gl_VertexID);
  vec3 seed = vec3(hash12(vec2(id, 1.0)), hash12(vec2(id, 7.0)), hash12(vec2(id, 13.0)));
  float box = 7.0;
  vec3 drift = vec3(0.035, -0.012, 0.018) * uTime
    + 0.12 * vec3(sin(uTime * 0.31 + seed.y * 40.0), sin(uTime * 0.23 + seed.z * 40.0), sin(uTime * 0.27 + seed.x * 40.0));
  vec3 p = seed * box + drift;
  vec3 c = uCamPos + uFwd * 2.0;
  p = c + mod(p - c, box) - box * 0.5;
  vec3 s = (uShadowMat * vec4(p, 1.0)).xyz * 0.5 + 0.5;
  float vis = textureLod(uShadow, s, 0.0);
  vec4 clip = uViewProj * vec4(p, 1.0);
  gl_Position = clip; vDepth = clip.w;
  vec3 d = normalize(p - uCamPos);
  float fwd = 0.25 + 2.5 * pow(max(dot(d, uSunDir), 0.0), 4.0);
  float tumble = 0.35 + 0.65 * pow(0.5 + 0.5 * sin(uTime * (0.7 + seed.x * 2.0) + seed.z * 30.0), 3.0);
  float sizePx = uHeight * (0.0016 + 0.0028 * seed.y * seed.y * seed.y) / max(clip.w, 0.5) * 1.6;
  float fade = smoothstep(0.25, 0.8, clip.w) * (1.0 - smoothstep(3.0, 4.2, length(p - c)));
  gl_PointSize = clamp(sizePx, 1.0, 7.0);
  vCol = uSunE * vis * fwd * tumble * fade * 0.11 * min(1.0, sizePx * sizePx + 0.15);
}`;

export const MOTES_FS = `
${LINEARIZE}
in vec3 vCol; in float vDepth;
uniform vec2 uSize;
out vec4 outColor;
void main(){
  vec2 q = gl_PointCoord * 2.0 - 1.0;
  float a = max(0.0, 1.0 - dot(q, q));
  if (linDepth(texture(uDepth, gl_FragCoord.xy / uSize).r) < vDepth) discard;
  outColor = vec4(vCol * a, 0.0);
}`;

export const TAA_FS = `
${COMMON}
in vec2 vUv;
uniform sampler2D uCurrent, uHistory, uDepth;
uniform mat4 uInvViewProj, uPrevViewProj;
uniform vec2 uJitterUv;
uniform float uReset;
out vec4 outColor;
vec3 toY(vec3 c){ c /= 1.0 + lum(c); return vec3(dot(c, vec3(0.25, 0.5, 0.25)), dot(c, vec3(0.5, 0.0, -0.5)), dot(c, vec3(-0.25, 0.5, -0.25))); }
vec3 fromY(vec3 c){ vec3 r = vec3(c.x + c.y - c.z, c.x + c.z, c.x - c.y - c.z); r = max(r, 0.0); return r / max(1.0 - lum(r), 1e-4); }
vec3 catmull(sampler2D t, vec2 uv){
  vec2 size = vec2(textureSize(t, 0)); vec2 p = uv * size; vec2 c = floor(p - 0.5) + 0.5; vec2 f = p - c;
  vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f)), w1 = 1.0 + f * f * (-2.5 + 1.5 * f), w2 = f * (0.5 + f * (2.0 - 1.5 * f)), w3 = f * f * (-0.5 + 0.5 * f);
  vec2 w12 = w1 + w2; vec2 o12 = (c + w2 / w12) / size, o0 = (c - 1.0) / size, o3 = (c + 2.0) / size;
  vec3 s = textureLod(t, vec2(o12.x, o0.y), 0.0).rgb * w12.x * w0.y + textureLod(t, vec2(o0.x, o12.y), 0.0).rgb * w0.x * w12.y
    + textureLod(t, o12, 0.0).rgb * w12.x * w12.y + textureLod(t, vec2(o3.x, o12.y), 0.0).rgb * w3.x * w12.y + textureLod(t, vec2(o12.x, o3.y), 0.0).rgb * w12.x * w3.y;
  float ws = w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y;
  return max(s / ws, 0.0);
}
void main(){
  // temporal upscaling: this output pixel in input texels, undoing the frame's jitter (same size = plain TAA)
  ivec2 mx = textureSize(uCurrent, 0) - 1;
  vec2 pin = (vUv + uJitterUv) * vec2(mx + 1) - 0.5;
  ivec2 ip = clamp(ivec2(floor(pin + 0.5)), ivec2(0), mx);
  vec3 m1 = vec3(0.0), m2 = vec3(0.0), cur = vec3(0.0); float cw = 0.0;
  float closest = 1.0, conf = 0.0;
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    ivec2 q = clamp(ip + ivec2(x, y), ivec2(0), mx);
    vec3 c = toY(texelFetch(uCurrent, q, 0).rgb);
    m1 += c; m2 += c * c;
    vec2 off = vec2(ip + ivec2(x, y)) - pin;
    float w = exp(-2.2 * dot(off, off));
    cur += c * w; cw += w; conf = max(conf, w);
    closest = min(closest, texelFetch(uDepth, q, 0).r);
  }
  cur /= cw; m1 /= 9.0; m2 /= 9.0;
  vec4 p = uInvViewProj * vec4(vUv * 2.0 - 1.0, closest * 2.0 - 1.0, 1.0);
  vec4 prev = uPrevViewProj * vec4(p.xyz / p.w, 1.0);
  vec2 puv = prev.xy / prev.w * 0.5 + 0.5;
  if (uReset > 0.5 || prev.w <= 0.0 || any(lessThan(puv, vec2(0.0))) || any(greaterThan(puv, vec2(1.0)))) {
    outColor = vec4(textureLod(uCurrent, vUv + uJitterUv, 0.0).rgb, 1.0); return;
  }
  vec3 sig = sqrt(max(m2 - m1 * m1, 0.0));
  vec3 h = toY(catmull(uHistory, puv));
  vec3 lo = m1 - sig * 1.15, hi = m1 + sig * 1.15;
  vec3 center = 0.5 * (hi + lo), ext = 0.5 * (hi - lo) + 1e-4;
  vec3 v = h - center; vec3 u = abs(v / ext); float k = max(u.x, max(u.y, u.z));
  if (k > 1.0) h = center + v / k;
  float speed = length((puv - vUv) * vec2(textureSize(uCurrent, 0)));
  outColor = vec4(fromY(mix(h, cur, mix(0.09, 0.2, clamp(speed / 12.0, 0.0, 1.0)) * mix(0.35, 1.0, conf))), 1.0);
}`;

export const COPY_FS = `
in vec2 vUv; uniform sampler2D uSrc; out vec4 outColor;
void main(){ outColor = texture(uSrc, vUv); }`;

export const DOWN_FS = `
${COMMON}
in vec2 vUv; uniform sampler2D uSrc; uniform float uKaris; out vec4 outColor;
vec3 s(vec2 o){ return min(textureLod(uSrc, vUv + o / vec2(textureSize(uSrc, 0)), 0.0).rgb, vec3(3000.0)); }
vec4 grp(vec3 a, vec3 b, vec3 c, vec3 d){ vec3 m = (a + b + c + d) * 0.25; float w = uKaris > 0.5 ? 1.0 / (1.0 + lum(m) * 0.25) : 1.0; return vec4(m * w, w); }
void main(){
  vec3 a = s(vec2(-2,-2)), b = s(vec2(0,-2)), c = s(vec2(2,-2)), d = s(vec2(-2,0)), e = s(vec2(0,0)), f = s(vec2(2,0)),
       g = s(vec2(-2,2)), h = s(vec2(0,2)), i = s(vec2(2,2)), j = s(vec2(-1,-1)), k = s(vec2(1,-1)), l = s(vec2(-1,1)), m = s(vec2(1,1));
  vec4 r = grp(j,k,l,m) * 0.5 + grp(a,b,d,e) * 0.125 + grp(b,c,e,f) * 0.125 + grp(d,e,g,h) * 0.125 + grp(e,f,h,i) * 0.125;
  outColor = vec4(r.rgb / r.a, 1.0);
}`;

export const UP_FS = `
in vec2 vUv; uniform sampler2D uSrc; out vec4 outColor;
void main(){
  vec2 t = 1.0 / vec2(textureSize(uSrc, 0));
  vec3 r = vec3(0.0);
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++)
    r += textureLod(uSrc, vUv + vec2(x, y) * t, 0.0).rgb * float((2 - abs(x)) * (2 - abs(y)));
  outColor = vec4(r / 16.0, 0.6);   // blended: keeps energy across the chain
}`;

export const LUM_FS = `
${COMMON}
in vec2 vUv; uniform sampler2D uSrc; out vec4 outColor;
void main(){
  float s = 0.0;
  for (int i = 0; i < 4; i++) s += log(clamp(lum(textureLod(uSrc, vUv + (vec2(i & 1, i >> 1) - 0.5) / 128.0, 0.0).rgb), 1e-3, 12.0));
  vec2 c = vUv - 0.5;
  float w = exp(-dot(c, c) * 5.0) + 0.15;
  outColor = vec4(s * 0.25 * w, w, 0.0, 1.0);
}`;

export const ADAPT_FS = `
uniform sampler2D uLum, uPrev; uniform float uDt, uReset; out vec4 outColor;
void main(){
  vec4 m = texelFetch(uLum, ivec2(0), 6);
  float target = m.r / m.g;
  float prev = texelFetch(uPrev, ivec2(0), 0).r;
  float rate = target > prev ? 2.2 : 0.9;   // eyes close quickly, open slowly
  outColor = vec4(uReset > 0.5 ? target : prev + (target - prev) * (1.0 - exp(-uDt * rate)), 0.0, 0.0, 1.0);
}`;

export const FINAL_FS = `
${COMMON}
in vec2 vUv;
uniform sampler2D uHdr, uBloom, uDirt, uAdapt, uDepth;
uniform mat4 uInvViewProj, uPrevViewProj;
uniform float uAspect, uBodycam, uFrame, uHdrOut, uPeak, uExposureBias, uSkew, uShutter, uFade;
uniform vec2 uOut;
out vec4 outColor;

vec3 agxContrast(vec3 x){ vec3 x2 = x * x, x4 = x2 * x2;
  return 15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4 - 6.868 * x2 * x + 0.4298 * x2 + 0.1191 * x - 0.00232; }
vec3 agx(vec3 c){   // returns display-linear
  c = mat3(0.842479062, 0.0423282422, 0.0423756, 0.0784335999, 0.878468636, 0.0784336, 0.0792237451, 0.0791661274, 0.879142973) * max(c, 0.0);
  c = clamp((log2(max(c, 1e-10)) + 12.47393) / 16.5, 0.0, 1.0);
  c = agxContrast(c);
  float l = lum(c);                       // golden-hour look: a little more contrast and colour
  c = pow(max(c, 0.0), vec3(1.16));
  c = l + 1.22 * (c - l);
  c = mat3(1.19687900, -0.0528968517, -0.0529716355, -0.0980208811, 1.15190313, -0.0980434501, -0.0990297441, -0.0989611768, 1.15107367) * c;
  return pow(clamp(c, 0.0, 1.0), vec3(2.2));
}
vec3 oetf(vec3 c){ c = max(c, 0.0); return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }

vec2 lens(vec2 uv, float k){
  vec2 p = uv * 2.0 - 1.0;
  vec2 q = p * vec2(uAspect, 1.0) / length(vec2(uAspect, 1.0));
  p *= (1.0 + k * dot(q, q)) / (1.0 + k);
  p.x += uSkew * p.y;
  return p * 0.5 + 0.5;
}

void main(){
  vec2 p = vUv * 2.0 - 1.0;
  float r2 = dot(p * vec2(uAspect, 1.0), p * vec2(uAspect, 1.0)) / (uAspect * uAspect + 1.0);
  vec2 uv = lens(vUv, 0.24 * uBodycam);
  vec3 col;
#ifdef LIGHT_POST
  col = textureLod(uHdr, uv, 0.0).rgb;
  if (uBodycam > 0.5) {
    vec2 ca = (uv - 0.5) * 0.0045 * r2;
    col.r = textureLod(uHdr, uv + ca, 0.0).r;
    col.b = textureLod(uHdr, uv - ca, 0.0).b;
  }
#else
  // chromatic aberration and motion blur from camera movement
  float ca = 0.0045 * r2 * uBodycam;
  float z = texture(uDepth, uv).r;
  vec4 w = uInvViewProj * vec4(uv * 2.0 - 1.0, z * 2.0 - 1.0, 1.0);
  vec4 pr = uPrevViewProj * vec4(w.xyz / w.w, 1.0);
  vec2 vel = pr.w > 0.0 ? (uv - (pr.xy / pr.w * 0.5 + 0.5)) * uShutter : vec2(0.0);
  float vl = length(vel); if (vl > 0.035) vel *= 0.035 / vl;
  int n = vl * uOut.x > 1.5 ? 7 : 1;
  float j = ign(gl_FragCoord.xy, uFrame) - 0.5;
  vec2 dir = uv - 0.5;
  col = vec3(0.0);
  for (int i = 0; i < n; i++) {
    vec2 u = uv + (n > 1 ? vel * ((float(i) + j) / float(n - 1) - 0.5) : vec2(0.0));
    if (uBodycam > 0.5) {
      col.r += textureLod(uHdr, u + dir * ca, 0.0).r;
      col.g += textureLod(uHdr, u, 0.0).g;
      col.b += textureLod(uHdr, u - dir * ca, 0.0).b;
    } else col += textureLod(uHdr, u, 0.0).rgb;
  }
  col /= float(n);
#endif

  // cheap camera sharpening with its tell-tale halo
  vec2 px = 1.6 / vec2(textureSize(uHdr, 0));
  vec3 blur = 0.25 * (textureLod(uHdr, uv + vec2(px.x, px.y), 0.0).rgb + textureLod(uHdr, uv - vec2(px.x, px.y), 0.0).rgb
    + textureLod(uHdr, uv + vec2(-px.x, px.y), 0.0).rgb + textureLod(uHdr, uv + vec2(px.x, -px.y), 0.0).rgb);
  float cl = lum(col);
  col *= clamp((cl + mix(0.3, 0.75, uBodycam) * (cl - lum(blur))) / max(cl, 1e-5), 0.55, 1.7);

  vec3 bloom = textureLod(uBloom, uv, 0.0).rgb;
  col = mix(col, bloom, mix(0.045, 0.075, uBodycam)) + bloom * textureLod(uDirt, vUv, 0.0).rgb * 0.06 * uBodycam;

  float avg = exp(texelFetch(uAdapt, ivec2(0), 0).r);
  col *= clamp(0.17 * pow(max(avg, 1e-4), -0.86), 0.04, 24.0) * uExposureBias;

  col *= mix(1.0, 1.0 - 0.55 * smoothstep(0.18, 1.05, r2), mix(0.35, 1.0, uBodycam));   // vignette
  col *= mix(vec3(1.0), vec3(1.035, 1.0, 0.95), uBodycam);                              // white balance error

  vec3 lin = agx(col);
  if (uHdrOut > 0.5) lin *= 1.0 + (uPeak - 1.0) * (1.0 - exp(-max(lum(col) - 0.9, 0.0) * 0.22));
  vec3 enc = oetf(lin);
  enc = mix(enc, enc * 0.975 + 0.012, uBodycam);   // lifted blacks

  // sensor noise, strongest in the shadows
  float l = clamp(lum(enc), 0.0, 1.0);
  vec2 gp = floor(gl_FragCoord.xy / 1.4);
  float t = mod(uFrame, 997.0);
  float n1 = hash13(vec3(gp, t)) + hash13(vec3(gp + 37.0, t)) - 1.0;
  vec2 cp = floor(gp / 2.0);
  vec3 nc = vec3(hash13(vec3(cp + 5.0, t)), hash13(vec3(cp + 71.0, t)), hash13(vec3(cp + 113.0, t))) - 0.5;
  float amp = (0.012 + 0.05 * pow(1.0 - l, 3.0)) * uBodycam;
  enc += n1 * amp + nc * amp * 0.55;
  enc += (ign(gl_FragCoord.xy, uFrame) - 0.5) / 255.0;
  enc = max(enc * uFade, 0.0);
  if (uHdrOut < 0.5) enc = min(enc, 1.0);
  outColor = vec4(enc, 1.0);
}`;

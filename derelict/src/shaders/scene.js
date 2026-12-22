// Forward PBR: baked lightmap for sky + bounce, real-time sun, box-projected probe specular.
import { COMMON, SKY, SHADOW } from './common.js';

export const SCENE_VS = `
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec2 aUv0;
layout(location=3) in vec2 aUv1;
layout(location=4) in float aLayer;
layout(location=5) in vec3 aTint;
uniform mat4 uViewProj;
out vec3 vPos; out vec3 vN; out vec2 vUv0; out vec2 vUv1; flat out float vLayer; out vec3 vTint;
void main(){
  vPos = aPos; vN = aNormal; vUv0 = aUv0; vUv1 = aUv1; vLayer = aLayer; vTint = aTint;
  gl_Position = uViewProj * vec4(aPos, 1.0);
}`;

export const SHADOW_FS = `
in vec2 vUv0; flat in float vLayer;
uniform sampler2DArray uAlbedo;
void main(){
#ifdef CUTOUT
  if (texture(uAlbedo, vec3(vUv0.x, 1.0 - vUv0.y, floor(vLayer + 0.5))).a < 0.45) discard;
#endif
}`;

// Sun visibility rendered once into lightmap space: phones trade 16 MB of memory for the per-pixel shadow search.
export const SUNBAKE_VS = `
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=3) in vec2 aUv1;
out vec3 vPos; out vec3 vN;
void main(){
  vPos = aPos; vN = aNormal;
  gl_PointSize = 3.0;   // tiny clutter shares one texel per triangle: only points reach it
  gl_Position = vec4(aUv1 * 2.0 - 1.0, 0.0, 1.0);
}`;
export const SUNBAKE_FS = `
${COMMON}
${SHADOW}
in vec3 vPos; in vec3 vN;
uniform vec3 uSunDir;
out vec4 outColor;
void main(){
  vec3 N = normalize(vN);
  float ngl = dot(N, uSunDir);
  float vis = ngl > -0.02 ? sunShadow(vPos, N, ign(gl_FragCoord.xy, 0.0) * 6.2831) * smoothstep(-0.02, 0.06, ngl) : 0.0;
  outColor = vec4(0.004 + 0.996 * vis);   // 0 is kept for texels nothing was drawn into
}`;
// grows chart edges by a texel so bilinear sampling never reads an empty one
export const DILATE_FS = `
uniform sampler2D uSrc;
out vec4 outColor;
void main(){
  ivec2 p = ivec2(gl_FragCoord.xy), hi = textureSize(uSrc, 0) - 1;
  float v = texelFetch(uSrc, p, 0).r;
  if (v == 0.0)
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++)
      v = max(v, texelFetch(uSrc, clamp(p + ivec2(x, y), ivec2(0), hi), 0).r);
  outColor = vec4(v);
}`;

// Value noise read from a small 3D texture: one fetch instead of eight hashes, several times per pixel.
export const TNOISE = `
uniform mediump sampler3D uValue;
float tnoise(vec3 x){
  vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return textureLod(uValue, (i + f + 0.5) / 32.0, 0.0).r;
}
#define vnoise tnoise
`;

export const PROBES = `
uniform sampler2DArray uProbeSpec;
uniform sampler2DArray uProbeIrr;
uniform int uProbeCount;
uniform vec3 uProbePos[6], uProbeMin[6], uProbeMax[6];
// the two most relevant probes for a world position
void pickProbes(vec3 p, out ivec2 id, out vec2 w){
  id = ivec2(0); w = vec2(0.0);
  for (int i = 0; i < uProbeCount; i++) {
    vec3 d = min(p - uProbeMin[i], uProbeMax[i] - p);
    float inside = min(d.x, min(d.y, d.z));
    vec3 ext = uProbeMax[i] - uProbeMin[i];
    float wi = smoothstep(-0.6, 0.6, inside) / (0.3 + 0.01 * ext.x * ext.y * ext.z) + 1e-4 / (1.0 + dot(p - uProbePos[i], p - uProbePos[i]));
    if (wi > w.x) { w.y = w.x; id.y = id.x; w.x = wi; id.x = i; }
    else if (wi > w.y) { w.y = wi; id.y = i; }
  }
  w /= max(w.x + w.y, 1e-9);
}
vec3 boxDir(int i, vec3 p, vec3 r){
  vec3 rr = vec3(abs(r.x) < 1e-4 ? 1e-4 : r.x, abs(r.y) < 1e-4 ? 1e-4 : r.y, abs(r.z) < 1e-4 ? 1e-4 : r.z);
  vec3 t = max((uProbeMax[i] - p) / rr, (uProbeMin[i] - p) / rr);
  float d = max(min(t.x, min(t.y, t.z)), 0.05);
  return normalize(p + r * d - uProbePos[i]);
}
vec3 probeSpec(ivec2 id, vec2 w, vec3 p, vec3 r, float rough){
  float lod = rough * 5.0;
  vec3 c = textureLod(uProbeSpec, vec3(equirectUv(boxDir(id.x, p, r)), float(id.x)), lod).rgb * w.x;
  if (w.y > 0.01) c += textureLod(uProbeSpec, vec3(equirectUv(boxDir(id.y, p, r)), float(id.y)), lod).rgb * w.y;
  return c;
}
vec3 probeIrr(ivec2 id, vec2 w, vec3 n){
  vec2 uv = equirectUv(n);
  return textureLod(uProbeIrr, vec3(uv, float(id.x)), 0.0).rgb * w.x + textureLod(uProbeIrr, vec3(uv, float(id.y)), 0.0).rgb * w.y;
}
`;

export const BRDF = `
float D_ggx(float nh, float a){ float a2 = a * a; float d = nh * nh * (a2 - 1.0) + 1.0; return a2 / (PI * d * d); }
float V_smith(float nv, float nl, float a){ float gv = nl * (nv * (1.0 - a) + a); float gs = nv * (nl * (1.0 - a) + a); return 0.5 / max(gv + gs, 1e-4); }
vec3 F_schlick(vec3 f0, float vh){ return f0 + (1.0 - f0) * pow(1.0 - vh, 5.0); }
// analytic split-sum environment BRDF (fit)
vec3 envBrdf(vec3 f0, float rough, float nv){
  vec4 r = rough * vec4(-1.0, -0.0275, -0.572, 0.022) + vec4(1.0, 0.0425, 1.04, -0.04);
  float a004 = min(r.x * r.x, exp2(-9.28 * nv)) * r.x + r.y;
  vec2 ab = vec2(-1.04, 1.04) * a004 + r.zw;
  return f0 * ab.x + ab.y * clamp(50.0 * f0.g, 0.0, 1.0);
}
`;

export const SCENE_FS = `
${COMMON}
${TNOISE}
${SHADOW}
${PROBES}
${BRDF}
in vec3 vPos; in vec3 vN; in vec2 vUv0; in vec2 vUv1; flat in float vLayer; in vec3 vTint;
uniform sampler2DArray uAlbedo, uNormalMap, uOrm;
uniform sampler2D uDecals, uLightmap;
uniform vec3 uSunDir, uSunE, uCamPos;
uniform float uFrame;
uniform int uLayerFlags[32];  // 1 = horizontal surfaces may be damp
uniform vec3 uTorchPos, uTorchDir;
uniform float uTorch, uDebug;
#ifdef SUN_BAKED
uniform sampler2D uSunVis;
#endif
// the survivor's own sun shadow and soft contact patches (two feet, one body)
uniform mediump sampler2DShadow uCharShadow;
uniform mat4 uCharMat;
uniform vec4 uBlob[3];
out vec4 outColor;
float contactShade(vec3 p){
  float k = 1.0;
  for (int i = 0; i < 3; i++) {
    vec3 d = p - uBlob[i].xyz;
    if (uBlob[i].w <= 0.0 || d.y < -0.1 || d.y > 0.45) continue;
    float r = i < 2 ? 0.13 : 0.4;
    k *= 1.0 - uBlob[i].w * exp(-dot(d.xz, d.xz) / (r * r)) * (1.0 - smoothstep(0.03, 0.4, abs(d.y)));
  }
  return k;
}
float charShadow(vec3 p){
  vec4 sp = uCharMat * vec4(p, 1.0);
  vec3 q = sp.xyz * 0.5 + 0.5;
  if (any(lessThan(q.xy, vec2(0.01))) || any(greaterThan(q.xy, vec2(0.99))) || q.z < 0.3) return 1.0;
  float t = 1.5 / float(textureSize(uCharShadow, 0).x), v = 0.0;
  for (int i = 0; i < 4; i++) v += textureLod(uCharShadow, vec3(q.xy + (vec2(i & 1, i >> 1) * 2.0 - 1.0) * t, min(q.z - 0.002, 0.9999)), 0.0);
  return v * 0.25;
}

mat3 cotangent(vec3 N, vec3 p, vec2 uv){
  vec3 dp1 = dFdx(p), dp2 = dFdy(p); vec2 d1 = dFdx(uv), d2 = dFdy(uv);
  vec3 dp2p = cross(dp2, N), dp1p = cross(N, dp1);
  vec3 T = dp2p * d1.x + dp1p * d2.x, B = dp2p * d1.y + dp1p * d2.y;
  float m = max(dot(T, T), dot(B, B));
  if (m < 1e-20) return mat3(vec3(1,0,0), vec3(0,1,0), N);
  float s = inversesqrt(m);
  return mat3(T * s, B * s, N);
}

void main(){
  vec3 Ng = normalize(vN);
  if (!gl_FrontFacing) Ng = -Ng;
  vec3 V = normalize(uCamPos - vPos);
  float layer = floor(vLayer + 0.5);
  vec2 uv = vec2(vUv0.x, 1.0 - vUv0.y);

  vec3 albedo, N = Ng; float rough, metal = 0.0, ao = 1.0, alpha = 1.0;
#ifdef DECAL
  vec4 d = texture(uDecals, uv);
  if (d.a < 0.004) discard;
  albedo = d.rgb / d.a;
  // paint wears off the substrate
  float wear = vnoise(vPos * 23.0) * 0.6 + vnoise(vPos * 71.0) * 0.4;
  alpha = d.a * mix(0.78, 1.0, smoothstep(0.18, 0.5, wear));
  albedo *= 0.85 + 0.3 * vnoise(vPos * 9.0);
  rough = clamp(vLayer, 0.08, 1.0);
#else
  vec4 a = texture(uAlbedo, vec3(uv, layer));
  #ifdef CUTOUT
  vec2 ts = vUv0 * vec2(textureSize(uAlbedo, 0).xy);
  float mip = max(0.0, 0.5 * log2(max(dot(dFdx(ts), dFdx(ts)), dot(dFdy(ts), dFdy(ts))) + 1e-8));
  if (a.a * (1.0 + mip * 0.25) < 0.35 + 0.25 * ign(gl_FragCoord.xy, uFrame)) discard;
  #endif
  albedo = a.rgb * vTint;
  vec3 orm = texture(uOrm, vec3(uv, layer)).rgb;
  ao = orm.r; rough = orm.g; metal = orm.b;
  vec3 tn = texture(uNormalMap, vec3(uv, layer)).xyz * 2.0 - 1.0;
  tn.xy *= 1.15;
  N = normalize(cotangent(Ng, vPos, vUv0) * normalize(tn));
  if (dot(N, V) < 0.02) N = normalize(N + V * (0.02 - dot(N, V)));
  // large scale grime so tiling never reads
#ifdef LITE
  albedo *= mix(0.72, 1.16, smoothstep(0.2, 0.8, vnoise(vPos * 0.9)));
#else
  float macro = vnoise(vPos * 0.55) * 0.55 + vnoise(vPos * 1.9) * 0.3 + vnoise(vPos * 7.0) * 0.15;
  albedo *= mix(0.68, 1.2, smoothstep(0.2, 0.8, macro));
  rough = clamp(rough * mix(1.12, 0.88, vnoise(vPos * 1.3 + 7.0)), 0.04, 1.0);
#endif
  // damp patches on floors
  if (uLayerFlags[int(layer)] == 1 && Ng.y > 0.9) {
    float wet = smoothstep(0.66, 0.78, vnoise(vec3(vPos.xz * 0.7, 3.7)) * 0.75 + vnoise(vec3(vPos.xz * 3.1, 1.0)) * 0.25);
    albedo *= mix(1.0, 0.55, wet);
    rough = mix(rough, 0.07, wet);
    N = normalize(mix(N, Ng, wet * 0.85));
  }
#endif
  // geometric specular anti-aliasing
#ifndef LITE
  vec3 ddxN = dFdx(N), ddyN = dFdy(N);
  rough = sqrt(clamp(rough * rough + min(0.5 * (dot(ddxN, ddxN) + dot(ddyN, ddyN)), 0.2), 0.002, 1.0));
#endif

  vec3 f0 = mix(vec3(0.04), albedo, metal);
  vec3 diffCol = albedo * (1.0 - metal);
  float nv = clamp(dot(N, V), 1e-3, 1.0);

  // indirect
  vec3 lm = texture(uLightmap, vUv1).rgb;
  ivec2 pid; vec2 pw; pickProbes(vPos + Ng * 0.05, pid, pw);
#ifdef LITE
  pw = vec2(1.0, 0.0);   // one reflection probe
  vec3 irrG = probeIrr(pid, pw, Ng), irrN = irrG;
#else
  vec3 irrG = probeIrr(pid, pw, Ng), irrN = probeIrr(pid, pw, N);
#endif
  // normal maps under bounce light: ratio of probe irradiance plus a subtle key from the openings
  vec3 keyDir = normalize(vec3(uSunDir.x, 0.75, uSunDir.z));
  float dirTerm = clamp((lum(irrN) + 1e-3) / (lum(irrG) + 1e-3), 0.6, 1.5) * clamp(1.0 + 0.55 * dot(N - Ng, keyDir), 0.55, 1.45);
  vec3 indirectDiff = diffCol * lm * dirTerm * mix(1.0, ao, 0.85);

  float contact = contactShade(vPos);
  indirectDiff *= contact;
  vec3 R = reflect(-V, N);
  R = normalize(mix(R, N, rough * rough));
  float horizon = clamp(1.0 + 1.2 * dot(R, Ng), 0.0, 1.0);
  float specOcc = clamp(lum(lm) / (lum(irrG) + 1e-3), 0.0, 1.25);
  specOcc *= clamp(pow(nv + ao, exp2(-16.0 * rough - 1.0)) - 1.0 + ao, 0.0, 1.0) * horizon * horizon;
  vec3 indirectSpec = probeSpec(pid, pw, vPos, R, rough) * envBrdf(f0, rough, nv) * specOcc * contact;

  // sun
  vec3 direct = vec3(0.0);
  float nl = dot(N, uSunDir), ngl = dot(Ng, uSunDir);
  if (nl > 0.0 && ngl > -0.02) {
#ifdef SUN_BAKED
    float vis = clamp((texture(uSunVis, vUv1).r - 0.004) / 0.996, 0.0, 1.0);
#else
    float vis = sunShadow(vPos, Ng, ign(gl_FragCoord.xy, uFrame) * 6.2831);
#endif
    vis *= smoothstep(-0.02, 0.06, ngl) * clamp(ao * ao + 2.0 * nl * nl, 0.0, 1.0);
    if (vis > 0.0) vis *= charShadow(vPos);
    if (vis > 0.0) {
      vec3 H = normalize(V + uSunDir);
      float nh = clamp(dot(N, H), 0.0, 1.0), vh = clamp(dot(V, H), 0.0, 1.0);
      float al = max(rough * rough, 0.003);
      vec3 F = F_schlick(f0, vh);
      vec3 spec = D_ggx(nh, al) * V_smith(nv, nl, al) * F;
      direct = (diffCol / PI * (1.0 - F) + min(spec, vec3(30.0))) * uSunE * nl * vis;
    }
  }

  // hand torch
  vec3 torch = vec3(0.0);
  if (uTorch > 0.0) {
    vec3 L = uTorchPos - vPos; float d2 = dot(L, L); L /= sqrt(d2);
    float cone = dot(-L, uTorchDir);
    float spot = smoothstep(0.86, 0.985, cone) * (0.75 + 0.25 * smoothstep(0.975, 0.999, cone) + 0.12 * sin(cone * 260.0));
    float tnl = max(dot(N, L), 0.0);
    vec3 H = normalize(V + L); float al = max(rough * rough, 0.01);
    vec3 spec = D_ggx(max(dot(N, H), 0.0), al) * V_smith(nv, max(tnl, 1e-3), al) * F_schlick(f0, max(dot(V, H), 0.0));
    torch = (diffCol / PI + min(spec, vec3(8.0))) * tnl * spot * uTorch * vec3(1.0, 0.93, 0.82) / (1.0 + d2);
  }

  vec3 indirect = indirectDiff + indirectSpec;
  vec3 color = indirect + direct + torch;
  if (uDebug == 1.0) color = lm;
  else if (uDebug == 2.0) color = albedo;
  else if (uDebug == 3.0) color = N * 0.5 + 0.5;
#ifdef DECAL
  outColor = vec4(color * alpha, alpha);
#else
  // alpha carries the share of indirect light so AO only darkens that
  outColor = vec4(color, clamp(lum(indirect) / (lum(color) + 1e-5), 0.0, 1.0));
#endif
}`;

export const GLASS_FS = `
${COMMON}
${TNOISE}
${SHADOW}
${PROBES}
${SKY}
in vec3 vPos; in vec3 vN;
uniform vec3 uCamPos;
uniform float uFrame;
out vec4 outColor;
void main(){
  vec3 N = normalize(vN);
  vec3 V = normalize(uCamPos - vPos);
  if (dot(N, V) < 0.0) N = -N;
  // old glass is never flat
  N = normalize(N + 0.025 * (vec3(vnoise(vPos * 6.0), vnoise(vPos * 6.0 + 19.0), vnoise(vPos * 6.0 + 41.0)) - 0.5));
  float nv = clamp(dot(N, V), 0.0, 1.0);
  float F = 0.06 + 0.94 * pow(1.0 - nv, 5.0);
  ivec2 pid; vec2 pw; pickProbes(vPos + N * 0.05, pid, pw);
  float streak = vnoise(vec3((vPos.x + vPos.z) * 14.0, vPos.y * 1.6, 0.0));
  float blot = vnoise(vPos * 3.2) * 0.6 + vnoise(vPos * 11.0) * 0.4;
  float speck = smoothstep(0.72, 0.9, vnoise(vPos * 55.0));
  float dirt = clamp(smoothstep(0.42, 0.85, blot) * 0.55 + streak * streak * 0.22 + speck * 0.35 + 0.07, 0.0, 0.85);
  vec3 refl = probeSpec(pid, pw, vPos, reflect(-V, N), 0.03 + dirt * 0.3) * F;
  float vis = sunShadow(vPos, -V, ign(gl_FragCoord.xy, uFrame) * 6.2831);
  // grime lights up when the low sun is behind the pane
  float fwd = pow(clamp(dot(-V, uSunDir), 0.0, 1.0), 6.0);
  vec3 dirtCol = vec3(0.30, 0.24, 0.16) * (probeIrr(pid, pw, V) * 0.8 + probeIrr(pid, pw, -V) * 0.4 + uSunE * vis * (0.03 + 0.35 * fwd));
  float alpha = clamp(dirt + F * 0.5, 0.0, 0.92);
  outColor = vec4(refl + dirtCol * dirt, alpha);
}`;

export const SKY_FS = `
${COMMON}
${SKY}
in vec2 vUv;
uniform mat4 uInvViewProj;
uniform vec3 uCamPos;
out vec4 outColor;
void main(){
  vec4 p = uInvViewProj * vec4(vUv * 2.0 - 1.0, 1.0, 1.0);
  vec3 d = normalize(p.xyz / p.w - uCamPos);
  vec3 c = skyBase(d);
  float cs = dot(d, uSunDir);
  vec3 sunCol = uSunE / max(lum(uSunE), 1e-4);
  // high thin cloud, lit warm toward the sun
  if (d.y > 0.01) {
    vec2 q = d.xz / (d.y + 0.12) * 1.6;
    float n = vnoise(vec3(q * vec2(0.8, 2.2), 0.0)) * 0.55 + vnoise(vec3(q * 3.1, 2.0)) * 0.3 + vnoise(vec3(q * 9.0, 5.0)) * 0.15;
    float cl = smoothstep(0.5, 0.82, n) * smoothstep(0.02, 0.2, d.y);
    c = mix(c, c * 1.15 + sunCol * lum(uSkyHorizon * uSkyStrength) * (0.25 + 1.2 * pow(max(cs, 0.0), 4.0)), cl * 0.7);
  }
  // aureole and disc
  c += sunCol * lum(uSunE) * (0.02 * pow(max(cs, 0.0), 40.0) + 0.12 * pow(max(cs, 0.0), 900.0));
  c += sunCol * lum(uSunE) * 120.0 * smoothstep(0.999962, 0.999985, cs);
  // distant skyline swallowed by haze
  float az = atan(d.z, d.x);
  for (int i = 0; i < 2; i++) {
    float fi = float(i);
    float x = az * (38.0 + 41.0 * fi);
    float cell = floor(x);
    float h = (0.012 + 0.05 * pow(hash12(vec2(cell, fi)), 2.0)) * (1.0 - 0.45 * fi) + 0.008 * step(0.8, hash12(vec2(cell, 9.0 + fi))) * step(abs(fract(x) - 0.5), 0.06);
    if (d.y < h) {
      vec3 base = mix(uSkyGround * uSkyStrength * 0.55, uSkyHorizon * uSkyStrength, i == 0 ? 0.62 : 0.32);
      float win = step(0.93, hash12(floor(vec2(x * 7.0, d.y * 420.0)))) * step(0.0, d.y);
      c = mix(base + sunCol * win * lum(uSunE) * 0.04, c, smoothstep(h - 0.0015, h, d.y));
    }
  }
  outColor = vec4(c, 0.0);
}`;

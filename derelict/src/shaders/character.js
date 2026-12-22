// Skinned survivor: GPU skinning, probe + sun + torch lighting, treatments by material kind.
import { COMMON, SHADOW } from './common.js';
import { TNOISE, PROBES, BRDF } from './scene.js';

const SKIN = `
layout(location=0) in vec3 aPos;
layout(location=3) in uvec4 aJoints;
layout(location=4) in vec4 aWeights;
uniform highp sampler2D uBones;   // one row per joint: three rows of its affine matrix
uniform mat4 uModel;
mat4 joint(uint i){
  ivec2 p = ivec2(0, int(i));
  return transpose(mat4(texelFetch(uBones, p, 0), texelFetch(uBones, p + ivec2(1, 0), 0), texelFetch(uBones, p + ivec2(2, 0), 0), vec4(0, 0, 0, 1)));
}
mat4 skin(){
  mat4 m = joint(aJoints.x) * aWeights.x + joint(aJoints.y) * aWeights.y;
  if (aWeights.z + aWeights.w > 0.001) m += joint(aJoints.z) * aWeights.z + joint(aJoints.w) * aWeights.w;
  return uModel * m;
}
`;

export const CHAR_VS = SKIN + `
layout(location=1) in vec3 aNormal;
layout(location=2) in vec2 aUv;
uniform mat4 uViewProj;
out vec3 vPos; out vec3 vN; out vec2 vUv; out vec3 vRest;
void main(){
  mat4 m = skin();
  vec4 w = m * vec4(aPos, 1.0);
  vPos = w.xyz; vN = mat3(m) * aNormal; vUv = aUv; vRest = aPos;
  gl_Position = uViewProj * w;
}`;

export const CHAR_DEPTH_VS = SKIN + `
uniform mat4 uViewProj;
void main(){ gl_Position = uViewProj * (skin() * vec4(aPos, 1.0)); }`;
export const CHAR_DEPTH_FS = `void main(){}`;

export const CHAR_FS = `
${COMMON}
${TNOISE}
${SHADOW}
${PROBES}
${BRDF}
in vec3 vPos; in vec3 vN; in vec2 vUv; in vec3 vRest;
uniform sampler2D uAlbedo, uNormalMap, uOrm;
uniform mediump sampler2DShadow uCharShadow;
uniform mat4 uCharMat;
uniform vec4 uBase;
uniform float uRough, uMetal, uHasNormal;
uniform int uKind;   // 0 plain, 1 skin, 2 hair, 3 cloth, 4 leather, 5 eye
uniform vec3 uSunDir, uSunE, uCamPos, uTorchPos, uTorchDir;
uniform float uTorch, uFrame, uFeet;
out vec4 outColor;

mat3 frame(vec3 N, vec3 p, vec2 uv){
  vec3 dp1 = dFdx(p), dp2 = dFdy(p); vec2 d1 = dFdx(uv), d2 = dFdy(uv);
  vec3 dp2p = cross(dp2, N), dp1p = cross(N, dp1);
  vec3 T = dp2p * d1.x + dp1p * d2.x, B = dp2p * d1.y + dp1p * d2.y;
  float m = max(dot(T, T), dot(B, B));
  if (m < 1e-20) return mat3(vec3(1,0,0), vec3(0,1,0), N);
  float s = inversesqrt(m);
  return mat3(T * s, B * s, N);
}
float selfShadow(vec3 p, vec3 n){
  vec4 sp = uCharMat * vec4(p + n * 0.012, 1.0);
  vec3 q = sp.xyz * 0.5 + 0.5;
  float t = 1.2 / float(textureSize(uCharShadow, 0).x), v = 0.0;
  for (int i = 0; i < 4; i++) v += textureLod(uCharShadow, vec3(q.xy + (vec2(i & 1, i >> 1) * 2.0 - 1.0) * t, min(q.z - 0.0015, 0.9999)), 0.0);
  return v * 0.25;
}

void main(){
  vec3 Ng = normalize(vN);
  if (!gl_FrontFacing) Ng = -Ng;
  vec3 V = normalize(uCamPos - vPos);
  vec4 tex = texture(uAlbedo, vUv);
  vec3 albedo = tex.rgb * uBase.rgb;
  if (uKind == 2 && tex.a < 0.2 + 0.45 * ign(gl_FragCoord.xy, uFrame)) discard;
  vec3 orm = texture(uOrm, vUv).rgb;
  float ao = orm.r, rough = clamp(uRough * orm.g, 0.06, 1.0), metal = uMetal * orm.b;
  vec3 N = Ng;
  mat3 tbn = frame(Ng, vPos, vUv);
  if (uHasNormal > 0.5) {
    vec3 tn = texture(uNormalMap, vUv).xyz * 2.0 - 1.0;
    tn.y = -tn.y;   // glTF uv runs down, the map's green runs up
    N = normalize(tbn * tn);
  }
  // wear and grime that stick to the body (rest pose space)
  float n1 = vnoise(vRest * 11.0), n2 = vnoise(vRest * 47.0 + 5.0);
  if (uKind == 3 || uKind == 4) {
    albedo *= mix(0.72, 1.28, n1 * 0.6 + n2 * 0.4);
    float mud = smoothstep(0.62, 0.1, vRest.y) * smoothstep(0.3, 0.75, vnoise(vRest * 23.0));
    albedo = mix(albedo, vec3(0.10, 0.072, 0.045), mud * 0.65);
    rough = mix(rough, 1.0, mud);
  } else if (uKind == 1) {
    albedo *= mix(vec3(0.82, 0.76, 0.74), vec3(1.12, 1.08, 1.05), n2);
    albedo *= mix(1.0, 0.65, smoothstep(0.55, 0.85, n1));
    rough = clamp(rough * mix(0.65, 1.05, n2), 0.25, 1.0);
  }
  if (dot(N, V) < 0.02) N = normalize(N + V * (0.02 - dot(N, V)));
  float nv = clamp(dot(N, V), 1e-3, 1.0);
  vec3 f0 = mix(vec3(uKind == 1 ? 0.028 : uKind == 3 ? 0.02 : 0.04), albedo, metal);
  vec3 diffCol = albedo * (1.0 - metal);

  ivec2 pid; vec2 pw; pickProbes(vPos, pid, pw);
  vec3 irr = probeIrr(pid, pw, N);
  // the feet and legs sit in the floor's own shade
  float ground = mix(0.55, 1.0, smoothstep(0.0, 0.9, vPos.y - uFeet)) * ao;
  vec3 color = diffCol * irr * 1.15 * ground;
  vec3 R = reflect(-V, N);
  R = normalize(mix(R, N, rough * rough));
  color += probeSpec(pid, pw, vPos, R, rough) * envBrdf(f0, rough, nv) * ground * (uKind == 3 ? 0.4 : 1.0);
  float sheen = uKind == 3 ? 0.55 : uKind == 4 ? 0.15 : 0.0;
  color += sheen * pow(1.0 - nv, 4.0) * (albedo + 0.02) * irr * ground;

  float vis = 0.0;
  if (dot(Ng, uSunDir) > -0.25) vis = sunShadow(vPos, Ng, ign(gl_FragCoord.xy, uFrame) * 6.2831) * selfShadow(vPos, Ng);
  // strands run along v
  vec3 strand = normalize(tbn[1] + Ng * (n2 - 0.5) * 0.5);
  float al = max(rough * rough, 0.01);
  for (int i = 0; i < 2; i++) {
    vec3 L; vec3 E;
    if (i == 0) { if (vis <= 0.0) continue; L = uSunDir; E = uSunE * vis; }
    else {
      if (uTorch <= 0.0) continue;
      L = uTorchPos - vPos; float d2 = dot(L, L); L /= sqrt(d2);
      E = vec3(1.0, 0.93, 0.82) * uTorch * smoothstep(0.86, 0.985, dot(-L, uTorchDir)) / (1.0 + d2);
    }
    float nl = dot(N, L), cnl = max(nl, 0.0);
    vec3 H = normalize(V + L);
    float vh = clamp(dot(V, H), 0.0, 1.0);
    vec3 F = F_schlick(f0, vh);
    if (uKind == 2) {
      float th = dot(strand, H), s = sqrt(max(1.0 - th * th, 0.0));
      float wrap = clamp(nl * 0.6 + 0.4, 0.0, 1.0);
      color += (albedo / PI + (albedo * 0.6 + 0.012) * pow(s, 80.0) + 0.008 * pow(s, 300.0)) * E * wrap;
      continue;
    }
    vec3 spec = D_ggx(max(dot(N, H), 0.0), al) * V_smith(nv, max(cnl, 1e-3), al) * F;
    vec3 diff = vec3(cnl);
    if (uKind == 1) {
      // light bleeds further in red than in blue past the terminator
      diff = clamp((nl + vec3(0.42, 0.2, 0.1)) / (1.0 + vec3(0.42, 0.2, 0.1)), 0.0, 1.0);
      diff *= diff * (1.0 + vec3(0.42, 0.2, 0.1)) * 0.5 + 0.5;
    }
    color += (diffCol / PI * diff + min(spec, vec3(12.0)) * cnl) * E;
  }
  outColor = vec4(color, 0.6);
}`;

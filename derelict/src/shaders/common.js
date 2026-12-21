// GLSL snippets shared between passes.
export const FULLSCREEN_VS = `
out vec2 vUv;
void main(){
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  vUv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 1.0, 1.0);   // far plane, so the sky only fills untouched pixels
}`;

export const COMMON = `
#define PI 3.14159265359
float lum(vec3 c){ return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
float hash12(vec2 p){ vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
float hash13(vec3 p){ p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
float vnoise(vec3 x){
  vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash13(i), hash13(i + vec3(1,0,0)), f.x), mix(hash13(i + vec3(0,1,0)), hash13(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(hash13(i + vec3(0,0,1)), hash13(i + vec3(1,0,1)), f.x), mix(hash13(i + vec3(0,1,1)), hash13(i + vec3(1,1,1)), f.x), f.y), f.z);
}
// interleaved gradient noise, animated
float ign(vec2 p, float frame){ p += 5.588238 * mod(frame, 64.0); return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
vec2 vogel(int i, int n, float phi){ float r = sqrt((float(i) + 0.5) / float(n)); float a = float(i) * 2.39996323 + phi; return r * vec2(cos(a), sin(a)); }
vec2 equirectUv(vec3 d){ return vec2(atan(d.z, d.x) / (2.0 * PI) + 0.5, acos(clamp(d.y, -1.0, 1.0)) / PI); }
`;

export const SKY = `
uniform vec3 uSkyZenith, uSkyHorizon, uSkyGround;
uniform float uSkyStrength;
uniform vec3 uSunDir;
uniform vec3 uSunE;
vec3 skyBase(vec3 d){
  vec3 c = d.y > 0.0 ? mix(uSkyHorizon, uSkyZenith, pow(d.y, 0.45)) : mix(uSkyHorizon, uSkyGround, min(1.0, -d.y * 6.0));
  return c * uSkyStrength;
}
`;

export const SHADOW_UNIFORMS = `
uniform sampler2DShadow uShadow;
uniform mat4 uShadowMat;
uniform vec3 uShadowSize;   // world width, height, depth range of the light box
uniform float uShadowTexel; // 1 / resolution
`;

// PCSS-like sun visibility against the static shadow map.
export const SHADOW = SHADOW_UNIFORMS + `
uniform sampler2D uShadowRaw;
uniform float uSunTan;
float sunShadow(vec3 wp, vec3 ng, float phi){
  vec4 sp = uShadowMat * vec4(wp + ng * (0.012 + uShadowSize.x * uShadowTexel * 1.2), 1.0);
  vec3 p = sp.xyz * 0.5 + 0.5;
  if (any(lessThan(p.xy, vec2(0.0))) || any(greaterThan(p.xy, vec2(1.0))) || p.z > 1.0) return 1.0;
  float bias = 0.018 / uShadowSize.z;
  vec2 toUv = 1.0 / uShadowSize.xy;
  float search = 0.12;
  float sum = 0.0, cnt = 0.0;
  for (int i = 0; i < BLOCKER_SAMPLES; i++) {
    vec2 o = vogel(i, BLOCKER_SAMPLES, phi) * search;
    float z = textureLod(uShadowRaw, p.xy + o * toUv, 0.0).r;
    if (z < p.z - bias - length(o) * 1.2 / uShadowSize.z) { sum += z; cnt += 1.0; }
  }
  float pen = cnt > 0.0 ? (p.z - sum / cnt) * uShadowSize.z * uSunTan : 0.0;
  pen = clamp(pen, uShadowSize.x * uShadowTexel * 1.3, 0.16);
  float vis = 0.0;
  for (int i = 0; i < PCF_SAMPLES; i++) {
    vec2 o = vogel(i, PCF_SAMPLES, phi) * pen;
    vis += textureLod(uShadow, vec3(p.xy + o * toUv, p.z - bias - length(o) * 0.9 / uShadowSize.z), 0.0);
  }
  return vis / float(PCF_SAMPLES);
}
`;

// HDR post chain: scene(MSAA) -> GTAO -> composite(AO, SSR, motion blur) -> bloom -> auto exposure -> bodycam grade.
import * as THREE from 'three';

const VERT = /* glsl */`out vec2 vUv; void main(){ vUv = position.xy*0.5+0.5; gl_Position = vec4(position.xy,0.0,1.0); }`;
const COMMON = /* glsl */`
precision highp float; precision highp sampler2D;
in vec2 vUv; out vec4 outColor;
uniform mat4 invProj; uniform mat4 proj;
vec3 viewPos(sampler2D d, vec2 uv){ float z = texture(d, uv).x; vec4 p = invProj*vec4(uv*2.0-1.0, z*2.0-1.0, 1.0); return p.xyz/p.w; }
float ign(vec2 p){ return fract(52.9829189*fract(dot(p, vec2(0.06711056,0.00583715)))); }
vec3 normalAt(sampler2D d, vec2 uv, vec2 px, vec3 p){
  vec3 r = viewPos(d, uv+vec2(px.x,0))-p, l = p-viewPos(d, uv-vec2(px.x,0));
  vec3 t = viewPos(d, uv+vec2(0,px.y))-p, b = p-viewPos(d, uv-vec2(0,px.y));
  return normalize(cross(abs(r.z)<abs(l.z)?r:l, abs(t.z)<abs(b.z)?t:b));
}`;

const GTAO = /* glsl */`
uniform sampler2D tDepth; uniform vec2 texel;
// sample depth at pixel centres, otherwise the reconstruction bands
vec3 posAt(vec2 uv){ return viewPos(tDepth, (floor(uv/texel)+0.5)*texel); }
void main(){
  vec2 uv0 = (floor(vUv/texel)+0.5)*texel;
  float raw = texture(tDepth, uv0).x;
  if (raw >= 1.0) { outColor = vec4(1.0, 1000.0, 0.0, 1.0); return; }
  vec3 P = viewPos(tDepth, uv0); vec3 V = normalize(-P); vec3 N = normalAt(tDepth, uv0, texel, P);
  const float R = 0.5;
  float rpx = min(R * proj[1][1] / max(-P.z, 0.1) * 0.5, 0.15);
  vec2 aspect = vec2(proj[0][0]/proj[1][1], 1.0);
  float noise = ign(gl_FragCoord.xy), jit = ign(gl_FragCoord.yx+17.0), vis = 0.0;
  const int SLICES = 3, STEPS = 6;
  for (int s=0;s<SLICES;s++){
    float phi = (float(s)+noise)*3.14159265/float(SLICES);
    vec2 om = vec2(cos(phi), sin(phi));
    vec3 dir = vec3(om, 0.0);
    vec3 ortho = dir - V*dot(dir,V);
    vec3 axis = normalize(cross(ortho, V));
    vec3 pN = N - axis*dot(N,axis); float lN = length(pN);
    float n = sign(dot(ortho,pN)) * acos(clamp(dot(pN,V)/max(lN,1e-4), -1.0, 1.0));
    float h[2];
    for (int side=0; side<2; side++){
      float sg = side==0 ? -1.0 : 1.0; float c = cos(n + sg*1.5707963);
      for (int i=0;i<STEPS;i++){
        float t = (float(i)+jit)/float(STEPS); t = t*t + 0.01;
        vec2 off = om*aspect*rpx*t;
        off *= max(1.0, 1.5/max(length(off/texel), 1e-4));
        vec3 D = posAt(uv0 + sg*off) - P;
        float len = length(D);
        float cc = dot(D/max(len,1e-5), V) - 0.04; // bias against self-occlusion
        c = max(c, mix(cc, c, clamp(len/R*len/R, 0.0, 1.0)));
      }
      h[side] = sg*acos(clamp(c,-1.0,1.0));
    }
    float a = 0.0;
    for (int side=0; side<2; side++) a += 0.25*(-cos(2.0*h[side]-n) + cos(n) + 2.0*h[side]*sin(n));
    vis += lN*a;
  }
  outColor = vec4(clamp(vis/float(SLICES),0.0,1.0), -P.z, 0.0, 1.0);
}`;

const COMPOSITE = /* glsl */`
uniform sampler2D tColor, tDepth, tAO; uniform vec2 texel, aoTexel;
uniform mat4 reproj; uniform vec3 upView;
uniform float aoStrength, ssrStrength, blurStrength;
float aoAt(float z){
  float s = 0.0, w = 0.0;
  for (int y=-1;y<=1;y++) for (int x=-1;x<=1;x++){
    vec2 a = texture(tAO, vUv + vec2(x,y)*aoTexel).xy;
    float k = exp(-abs(a.y - z)*12.0/max(z*0.15,0.2)) + 1e-4;
    s += a.x*k; w += k;
  }
  return s/w;
}
vec3 ssr(vec3 base, float gloss){
  vec3 P = viewPos(tDepth, vUv); vec3 N = normalAt(tDepth, vUv, texel, P);
  if (dot(N, upView) < 0.9) return base;
  N = upView;
  vec3 V = normalize(-P), R = reflect(-V, N);
  float t = 0.06, step_ = 0.08, prev = 0.0;
  for (int i=0;i<40;i++){
    prev = t; t += step_; step_ *= 1.1;
    vec3 Q = P + R*t; vec4 c = proj*vec4(Q,1.0); if (c.w <= 0.0) break;
    vec2 uv = c.xy/c.w*0.5+0.5; if (uv.x<0.0||uv.x>1.0||uv.y<0.0||uv.y>1.0) break;
    float diff = viewPos(tDepth, uv).z - Q.z;
    if (diff > 0.0 && diff < step_*2.0 + 0.1 && texture(tDepth,uv).x < 1.0){
      float a = prev, b = t;
      for (int k=0;k<5;k++){ float m = 0.5*(a+b); vec3 M = P+R*m; vec4 mc = proj*vec4(M,1.0);
        if (viewPos(tDepth, mc.xy/mc.w*0.5+0.5).z > M.z) b = m; else a = m; }
      vec4 hc = proj*vec4(P+R*b,1.0); uv = hc.xy/hc.w*0.5+0.5;
      vec2 e = smoothstep(vec2(0.0), vec2(0.1), uv)*smoothstep(vec2(0.0), vec2(0.1), 1.0-uv);
      float F = 0.04 + 0.96*pow(1.0 - max(dot(N,V),0.0), 5.0);
      return mix(base, min(texture(tColor,uv).rgb, vec3(8.0)), clamp(F*2.0+0.08,0.0,0.85)*gloss*e.x*e.y*ssrStrength);
    }
  }
  return base;
}
vec3 shade(vec2 uv){ return texture(tColor, uv).rgb; }
void main(){
  vec4 c = texture(tColor, vUv);
  float raw = texture(tDepth, vUv).x;
  vec3 col = c.rgb;
  if (ssrStrength > 0.0 && raw < 1.0 && c.a > 0.05) col = ssr(col, c.a);
  float z = -viewPos(tDepth, vUv).z;
  float ao = 1.0;
  if (aoStrength > 0.0 && raw < 1.0) { ao = aoAt(z); col *= mix(vec3(1.0), vec3(ao), aoStrength); }
  if (blurStrength > 0.0){
    vec4 p = reproj * vec4(vUv*2.0-1.0, raw*2.0-1.0, 1.0);
    vec2 vel = (vUv - (p.xy/p.w*0.5+0.5))*blurStrength;
    float l = length(vel); if (l > 0.025) vel *= 0.025/l;
    if (l > 0.0008){
      vec3 sum = col; float j = ign(gl_FragCoord.xy)-0.5;
      for (int i=0;i<7;i++) sum += shade(vUv + vel*((float(i)+j)/6.0-0.5))*mix(1.0,ao,aoStrength);
      col = sum/8.0;
    }
  }
  outColor = vec4(max(col, 0.0), 1.0);
}`;

const DOWN = /* glsl */`
uniform sampler2D tSrc; uniform vec2 texel; uniform float threshold;
vec3 s(float x, float y){ return min(texture(tSrc, vUv+vec2(x,y)*texel).rgb, vec3(40.0)); }
void main(){
  vec3 c = s(0.,0.)*0.125 + (s(-2.,2.)+s(2.,2.)+s(-2.,-2.)+s(2.,-2.))*0.03125 + (s(0.,2.)+s(-2.,0.)+s(2.,0.)+s(0.,-2.))*0.0625
    + (s(-1.,1.)+s(1.,1.)+s(-1.,-1.)+s(1.,-1.))*0.125;
  if (threshold > 0.0) { float l = max(c.r, max(c.g,c.b)); c *= max(l-threshold, 0.0)/max(l,1e-4); }
  outColor = vec4(c,1.0);
}`;
const UP = /* glsl */`
uniform sampler2D tSrc; uniform vec2 texel;
vec3 s(float x, float y){ return texture(tSrc, vUv+vec2(x,y)*texel).rgb; }
void main(){
  outColor = vec4((s(0.,0.)*4.0 + (s(-1.,0.)+s(1.,0.)+s(0.,-1.)+s(0.,1.))*2.0 + s(-1.,-1.)+s(1.,-1.)+s(-1.,1.)+s(1.,1.))/16.0, 1.0);
}`;
const LUM = /* glsl */`
uniform sampler2D tSrc;
void main(){
  float l = dot(texture(tSrc, vUv).rgb, vec3(0.2126,0.7152,0.0722));
  float w = 1.0 - 0.7*smoothstep(0.15, 0.6, length(vUv-0.5));
  outColor = vec4(log(clamp(l,0.0,20.0)+1e-3)*w, w, 0.0, 1.0);
}`;
const ADAPT = /* glsl */`
uniform sampler2D tLum, tPrev; uniform float rate;
void main(){
  vec2 m = textureLod(tLum, vec2(0.5), 10.0).xy;
  float cur = exp(m.x/max(m.y,1e-4));
  float prev = texture(tPrev, vec2(0.5)).x;
  outColor = vec4(rate >= 1.0 || prev <= 0.0 ? cur : mix(prev, cur, rate), 0.0, 0.0, 1.0);
}`;
const FINAL = /* glsl */`
uniform sampler2D tColor, tBloom, tExposure; uniform float exposure, bloomStrength, distortion, grain, time, aspect;
vec3 agxContrast(vec3 x){ vec3 x2=x*x, x4=x2*x2; return 15.5*x4*x2 - 40.14*x4*x + 31.96*x4 - 6.868*x2*x + 0.4298*x2 + 0.1191*x - 0.00232; }
vec3 agx(vec3 c){
  const mat3 toR2020 = mat3(0.6274,0.0691,0.0164, 0.3293,0.9195,0.0880, 0.0433,0.0113,0.8956);
  const mat3 toSRGB = mat3(1.6605,-0.1246,-0.0182, -0.5876,1.1329,-0.1006, -0.0728,-0.0083,1.1187);
  const mat3 inset = mat3(0.856627,0.137319,0.111898, 0.095121,0.761242,0.076799, 0.048252,0.101439,0.811302);
  const mat3 outset = mat3(1.127101,-0.141330,-0.141330, -0.110607,1.157824,-0.110607, -0.016494,-0.016494,1.251936);
  c = inset*(toR2020*c);
  c = clamp((log2(max(c,1e-10)) + 12.47393)/(4.026069+12.47393), 0.0, 1.0);
  c = agxContrast(c);
  // mild "punchy" look
  float l = dot(c, vec3(0.2126,0.7152,0.0722));
  c = pow(max(c,0.0), vec3(1.12)); c = l + (c - l)*1.12;
  c = outset*c;
  c = pow(max(c,0.0), vec3(2.2));
  return clamp(toSRGB*c, 0.0, 1.0);
}
vec2 distort(vec2 uv){
  vec2 p = (uv-0.5)*vec2(aspect,1.0); float corner = 0.25*(aspect*aspect+1.0);
  p *= (1.0 + distortion*dot(p,p)/corner)/(1.0 + distortion);
  return p/vec2(aspect,1.0)+0.5;
}
void main(){
  vec2 uv = distort(vUv);
  vec2 ca = (uv-0.5)*distortion*0.018*dot(uv-0.5,uv-0.5)*4.0;
  vec3 c = vec3(texture(tColor, uv-ca).r, texture(tColor, uv).g, texture(tColor, uv+ca).b);
  c = mix(c, texture(tBloom, uv).rgb, bloomStrength);
  float avg = texture(tExposure, vec2(0.5)).x;
  c *= exposure * clamp(pow(0.2/max(avg,1e-3), 0.55), 0.55, 2.2);
  c = agx(c);
  vec2 q = vUv-0.5; c *= 1.0 - distortion*3.5*pow(dot(q,q)*2.0, 2.0);
  c = mix(c*12.92, 1.055*pow(c, vec3(1.0/2.4))-0.055, step(0.0031308, c));
  float n = fract(sin(dot(gl_FragCoord.xy + fract(time*13.7)*91.7, vec2(12.9898,78.233)))*43758.5453) - 0.5;
  c += n*grain*(1.0-0.6*c) + (ign(gl_FragCoord.xy)-0.5)/255.0;
  outColor = vec4(c, 1.0);
}`;

export class Post {
  constructor(renderer) {
    this.r = renderer;
    this.quad = new THREE.Mesh(new THREE.BufferGeometry(), null);
    this.quad.geometry.setAttribute('position', new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
    this.quad.frustumCulled = false;
    this.cam = new THREE.Camera();
    this.invProj = new THREE.Matrix4();
    this.proj = new THREE.Matrix4();
    this.prevVP = new THREE.Matrix4();
    this.hasPrev = false;
    this.expIndex = 0;
    const mat = (frag, uniforms, extra = {}) => new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: 'in vec3 position;\n' + VERT, fragmentShader: COMMON + frag,
      uniforms: { invProj: { value: this.invProj }, proj: { value: this.proj }, ...uniforms },
      depthTest: false, depthWrite: false, ...extra,
    });
    const u = (value = null) => ({ value });
    this.mGtao = mat(GTAO, { tDepth: u(), texel: u(new THREE.Vector2()) });
    this.mComp = mat(COMPOSITE, {
      tColor: u(), tDepth: u(), tAO: u(), texel: u(new THREE.Vector2()), aoTexel: u(new THREE.Vector2()),
      reproj: u(new THREE.Matrix4()), upView: u(new THREE.Vector3()), aoStrength: u(1), ssrStrength: u(1), blurStrength: u(0),
    });
    this.mDown = mat(DOWN, { tSrc: u(), texel: u(new THREE.Vector2()), threshold: u(0) });
    this.mUp = mat(UP, { tSrc: u(), texel: u(new THREE.Vector2()) }, { blending: THREE.AdditiveBlending, transparent: true });
    this.mLum = mat(LUM, { tSrc: u() });
    this.mAdapt = mat(ADAPT, { tLum: u(), tPrev: u(), rate: u(1) });
    this.mFinal = mat(FINAL, {
      tColor: u(), tBloom: u(), tExposure: u(), exposure: u(1), bloomStrength: u(0.035), distortion: u(0.06), grain: u(0.03), time: u(0), aspect: u(1),
    });
    const small = (w, h, o = {}) => new THREE.WebGLRenderTarget(w, h, { type: THREE.HalfFloatType, depthBuffer: false, ...o });
    this.lum = small(64, 64, { generateMipmaps: true, minFilter: THREE.LinearMipmapNearestFilter });
    this.exp = [small(1, 1), small(1, 1)];
    this.width = 0;
  }

  setSize(w, h, preset) {
    w = Math.max(64, Math.round(w)); h = Math.max(64, Math.round(h));
    if (w === this.width && h === this.height && preset === this.preset) return;
    this.width = w; this.height = h; this.preset = preset;
    for (const t of [this.scene, this.comp, this.ao, ...(this.mips || [])]) t?.dispose();
    const rt = (W, H, o = {}) => new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType, depthBuffer: false, ...o });
    const depthTexture = new THREE.DepthTexture(w, h, THREE.UnsignedIntType);
    this.scene = rt(w, h, { samples: preset.samples, depthBuffer: true, depthTexture });
    this.comp = rt(w, h);
    this.ao = rt(w >> 1, h >> 1, { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    this.mips = [];
    for (let i = 1; i <= 6 && (w >> i) > 4 && (h >> i) > 4; i++) this.mips.push(rt(w >> i, h >> i));
  }

  pass(material, target) {
    this.quad.material = material;
    this.r.setRenderTarget(target);
    this.r.render(this.quad, this.cam);
  }

  render(scene, camera, { dt, time, exposure, instant }) {
    const r = this.r, p = this.preset;
    r.setRenderTarget(this.scene);
    r.setClearColor(0x000000, 0);
    r.clear();
    r.render(scene, camera);
    this.proj.copy(camera.projectionMatrix);
    this.invProj.copy(camera.projectionMatrixInverse);
    const depth = this.scene.depthTexture, texel = [1 / this.width, 1 / this.height];
    const autoClear = r.autoClear;
    r.autoClear = false;

    if (p.ao) {
      this.mGtao.uniforms.tDepth.value = depth;
      this.mGtao.uniforms.texel.value.set(...texel);
      this.pass(this.mGtao, this.ao);
    }
    const c = this.mComp.uniforms;
    const vp = new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    c.tColor.value = this.scene.texture; c.tDepth.value = depth; c.tAO.value = this.ao.texture;
    c.texel.value.set(...texel); c.aoTexel.value.set(1 / this.ao.width, 1 / this.ao.height);
    c.upView.value.set(0, 1, 0).transformDirection(camera.matrixWorldInverse);
    c.aoStrength.value = p.ao ? 0.85 : 0;
    c.ssrStrength.value = p.ssr ? 1 : 0;
    const blur = p.motionBlur && this.hasPrev && !instant;
    // shutter ~ 1/60 s regardless of frame rate
    c.blurStrength.value = blur ? Math.min(1, (1 / 60) / Math.max(dt, 1 / 240)) * 0.6 : 0;
    c.reproj.value.copy(this.prevVP).multiply(camera.matrixWorld).multiply(camera.projectionMatrixInverse);
    this.prevVP.copy(vp);
    this.hasPrev = true;
    this.pass(this.mComp, this.comp);

    // bloom
    let src = this.comp;
    for (let i = 0; i < this.mips.length; i++) {
      this.mDown.uniforms.tSrc.value = src.texture;
      this.mDown.uniforms.texel.value.set(1 / src.width, 1 / src.height);
      this.pass(this.mDown, this.mips[i]);
      src = this.mips[i];
    }
    for (let i = this.mips.length - 1; i > 0; i--) {
      this.mUp.uniforms.tSrc.value = this.mips[i].texture;
      this.mUp.uniforms.texel.value.set(1 / this.mips[i].width, 1 / this.mips[i].height);
      this.pass(this.mUp, this.mips[i - 1]);
    }

    // exposure with lag
    this.mLum.uniforms.tSrc.value = this.mips[Math.min(2, this.mips.length - 1)].texture;
    this.pass(this.mLum, this.lum);
    const a = this.mAdapt.uniforms;
    a.tLum.value = this.lum.texture;
    a.tPrev.value = this.exp[this.expIndex].texture;
    a.rate.value = instant ? 1 : 1 - Math.exp(-dt * 1.8);
    this.expIndex ^= 1;
    this.pass(this.mAdapt, this.exp[this.expIndex]);

    const f = this.mFinal.uniforms;
    f.tColor.value = this.comp.texture;
    f.tBloom.value = this.mips[0].texture;
    f.bloomStrength.value = p.bloom ? 0.04 / Math.max(1, this.mips.length * 0.35) : 0;
    f.tExposure.value = this.exp[this.expIndex].texture;
    f.exposure.value = exposure;
    f.time.value = time;
    f.aspect.value = this.width / this.height;
    this.pass(this.mFinal, null);
    r.autoClear = autoClear;
  }
}

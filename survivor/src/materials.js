// Upgrades the glTF materials by name prefix (see the asset contract).
import * as THREE from 'three';

export const shared = { sweat: { value: 0.35 } };

/** Pre-integrated skin scattering LUT (Penner): x = N.L in [-1,1], y = curvature. */
function skinLUT() {
  const W = 128, H = 64, data = new Uint8Array(W * H * 4);
  // sum-of-gaussians diffusion profile, distances in mm
  const g = [[0.0064, 0.233, 0.455, 0.649], [0.0484, 0.100, 0.336, 0.344], [0.187, 0.118, 0.198, 0],
    [0.567, 0.113, 0.007, 0.007], [1.99, 0.358, 0.004, 0], [7.41, 0.078, 0, 0]];
  const profile = (r, ch) => g.reduce((s, k) => s + k[ch + 1] * Math.exp(-r * r / (2 * k[0])) / (2 * Math.PI * k[0]), 0);
  for (let y = 0; y < H; y++) {
    const radius = 1 / (0.02 + (y / (H - 1)) * 0.5); // mm
    for (let x = 0; x < W; x++) {
      const theta = Math.acos(THREE.MathUtils.clamp((x / (W - 1)) * 2 - 1, -1, 1));
      const sum = [0, 0, 0], norm = [0, 0, 0];
      for (let i = 0; i < 160; i++) {
        const a = -Math.PI + (i + 0.5) * (2 * Math.PI / 160);
        const d = Math.abs(2 * radius * Math.sin(a * 0.5));
        const light = Math.max(0, Math.cos(theta + a));
        for (let c = 0; c < 3; c++) { const p = profile(d, c); sum[c] += light * p; norm[c] += p; }
      }
      const o = (y * W + x) * 4;
      for (let c = 0; c < 3; c++) data[o + c] = Math.round(Math.sqrt(sum[c] / norm[c]) * 255); // sqrt-encoded
      data[o + 3] = 255;
    }
  }
  const t = new THREE.DataTexture(data, W, H);
  t.magFilter = t.minFilter = THREE.LinearFilter;
  t.needsUpdate = true;
  return t;
}
let lut = null;

const NOISE = /* glsl */`
float h13(vec3 p){ p=fract(p*0.1031); p+=dot(p,p.zyx+31.32); return fract((p.x+p.y)*p.z); }
float vnoise(vec3 p){ vec3 i=floor(p), f=fract(p); f=f*f*(3.0-2.0*f);
  return mix(mix(mix(h13(i),h13(i+vec3(1,0,0)),f.x),mix(h13(i+vec3(0,1,0)),h13(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(h13(i+vec3(0,0,1)),h13(i+vec3(1,0,1)),f.x),mix(h13(i+vec3(0,1,1)),h13(i+vec3(1,1,1)),f.x),f.y),f.z); }
// Perturb a view-space normal by a height field using screen derivatives.
vec3 bumpN(vec3 p, vec3 N, float h){
  vec3 sx=dFdx(p), sy=dFdy(p), r1=cross(sy,N), r2=cross(N,sx); float det=dot(sx,r1);
  vec3 grad=sign(det)*(dFdx(h)*r1+dFdy(h)*r2);
  return normalize(abs(det)*N-grad);
}`;

/** Rest-pose position varying, so procedural detail sticks to the deforming surface. */
function addRest(shader) {
  shader.vertexShader = shader.vertexShader
    .replace('#include <common>', '#include <common>\nvarying vec3 vRest;')
    .replace('#include <begin_vertex>', '#include <begin_vertex>\nvRest = position;');
  shader.fragmentShader = shader.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vRest;\n' + NOISE);
}

/** Scene alpha stores glossiness for the reflection pass (0 = none). */
function writeGloss(shader, expr) {
  shader.fragmentShader = shader.fragmentShader.replace('#include <dithering_fragment>',
    `#include <dithering_fragment>\n gl_FragColor.a = ${expr};`);
}

function hook(mat, key, fn) {
  mat.onBeforeCompile = fn;
  mat.customProgramCacheKey = () => key;
  mat.needsUpdate = true;
}

function toPhysical(m) {
  if (m.isMeshPhysicalMaterial) return m;
  const p = new THREE.MeshPhysicalMaterial();
  THREE.MeshStandardMaterial.prototype.copy.call(p, m);
  p.defines = { STANDARD: '', PHYSICAL: '' };
  return p;
}

function skin(src) {
  lut ||= skinLUT();
  const m = toPhysical(src);
  m.metalness = 0; m.metalnessMap = null;
  m.ior = 1.4;
  m.clearcoat = 0.18; m.clearcoatRoughness = 0.22; // sweat film
  hook(m, 'skin', (s) => {
    s.uniforms.skinLut = { value: lut };
    s.uniforms.sweat = shared.sweat;
    addRest(s);
    const chunk = THREE.ShaderChunk.lights_physical_pars_fragment.replace(
      'reflectedLight.directDiffuse += irradiance * diffuseBRDF * ( 1.0 - F );',
      `float nl = dot( geometryNormal, directLight.direction );
       float curv = clamp( length(fwidth(geometryNormal)) / max(length(fwidth(geometryPosition)), 1e-6) * 0.012, 0.0, 1.0 );
       vec3 sc = texture2D( skinLut, vec2( nl * 0.5 + 0.5, curv ) ).rgb; sc *= sc;
       // thin-part backscatter (ears, nostrils)
       sc += vec3(0.35,0.07,0.03) * curv * pow(clamp(dot(geometryViewDir, -directLight.direction), 0.0, 1.0), 3.0);
       reflectedLight.directDiffuse += sc * directLight.color * diffuseBRDF * ( 1.0 - F );`);
    s.fragmentShader = s.fragmentShader
      .replace('#include <lights_physical_pars_fragment>', 'uniform sampler2D skinLut;\nuniform float sweat;\n' + chunk)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        float detailFade = 1.0 - smoothstep(0.0006, 0.002, length(fwidth(vRest)));
        float pores = vnoise(vRest*900.0)*0.7 + vnoise(vRest*2300.0)*0.3;
        normal = bumpN(-vViewPosition, normal, pores*0.00012*detailFade);
        float wet = smoothstep(0.35, 0.75, vnoise(vRest*38.0));
        float bead = smoothstep(0.78, 0.92, vnoise(vRest*520.0)) * wet * detailFade;`)
      .replace('#include <clearcoat_normal_fragment_maps>', `#include <clearcoat_normal_fragment_maps>
        clearcoatNormal = bumpN(-vViewPosition, clearcoatNormal, bead*0.00035*sweat);`)
      .replace('#include <lights_physical_fragment>', `#include <lights_physical_fragment>
        material.clearcoat = clamp(sweat*(0.25*wet + 0.8*bead), 0.0, 1.0);`);
    writeGloss(s, '0.0');
  });
  return m;
}

function cloth(src, leather) {
  const m = toPhysical(src);
  m.sheen = leather ? 0.15 : 0.55;
  m.sheenRoughness = leather ? 0.45 : 0.75;
  m.sheenColor.copy(m.color).lerp(new THREE.Color(0.5, 0.48, 0.45), 0.5).multiplyScalar(leather ? 0.3 : 0.45);
  hook(m, leather ? 'leather' : 'cloth', (s) => {
    addRest(s);
    s.fragmentShader = s.fragmentShader.replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
      float fade = 1.0 - smoothstep(0.0005, 0.0018, length(fwidth(vRest)));
      float weave = ${leather ? 'vnoise(vRest*420.0)' : '(sin((vRest.x+vRest.z)*3800.0)*sin(vRest.y*3800.0)*0.5+0.5)*0.5 + vnoise(vRest*700.0)*0.5'};
      normal = bumpN(-vViewPosition, normal, weave*0.00022*fade);`);
    writeGloss(s, '0.0');
  });
  return m;
}

function hair(src) {
  const m = toPhysical(src);
  m.side = THREE.DoubleSide;
  m.transparent = false;
  m.depthWrite = true;
  m.alphaTest = 0.0;
  m.alphaToCoverage = true;
  m.forceSinglePass = true;
  m.roughness = Math.max(0.35, Math.min(m.roughness, 0.55));
  m.metalness = 0;
  m.anisotropy = 0.75;
  m.anisotropyRotation = Math.PI / 2; // strands run along V
  m.specularIntensity = 0.5;
  hook(m, 'hair', (s) => {
    s.uniforms.coverage = { value: 1 };
    // sharpen coverage so strands stay dense at distance; without MSAA fall back to a hashed cut-out
    s.fragmentShader = s.fragmentShader.replace('#include <alphamap_fragment>', `#include <alphamap_fragment>
      #ifdef HAIR_HASHED
        if (diffuseColor.a < fract(52.9829189*fract(dot(gl_FragCoord.xy, vec2(0.06711056,0.00583715))))*0.8+0.1) discard;
      #else
        diffuseColor.a = clamp((diffuseColor.a - 0.35) / max(fwidth(diffuseColor.a), 1e-4) + 0.5, 0.0, 1.0) * 0.5 + diffuseColor.a * 0.5;
        if (diffuseColor.a < 0.02) discard;
      #endif`);
  });
  return m;
}

function cornea(src) {
  // only the specular catch-light: black base added on top of the iris
  const m = new THREE.MeshPhysicalMaterial({ name: src.name, color: 0x000000, roughness: 0.02, metalness: 0, ior: 1.376 });
  m.transparent = true; m.blending = THREE.AdditiveBlending; m.depthWrite = false;
  m.envMapIntensity = 1.4;
  return m;
}

export function setHairHashed(materials, hashed) {
  for (const m of materials) {
    if (!m.userData.isHair) continue;
    m.alphaToCoverage = !hashed;
    if (hashed) m.defines.HAIR_HASHED = ''; else delete m.defines.HAIR_HASHED;
    m.needsUpdate = true;
  }
}

/** Returns the list of final materials. */
export function upgradeCharacter(root, anisotropy) {
  const map = new Map();
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.castShadow = o.receiveShadow = true;
    o.frustumCulled = false;
    const convert = (src) => {
      if (map.has(src)) return map.get(src);
      const n = (src.name || '').toLowerCase();
      let m = src;
      if (n.startsWith('skin')) m = skin(src);
      else if (n.startsWith('cornea')) m = cornea(src);
      else if (n.startsWith('hair')) { m = hair(src); m.userData.isHair = true; }
      else if (n.startsWith('cloth')) m = cloth(src, false);
      else if (n.startsWith('leather')) m = cloth(src, true);
      else {
        if (n.startsWith('eye')) { m.roughness = 0.22; m.metalness = 0; }
        if (n.startsWith('teeth')) m.roughness = 0.28;
        hook(m, 'plain', (s) => writeGloss(s, '0.0'));
      }
      m.name = src.name;
      for (const k of ['map', 'normalMap', 'roughnessMap']) if (m[k]) m[k].anisotropy = anisotropy;
      map.set(src, m);
      return m;
    };
    o.material = Array.isArray(o.material) ? o.material.map(convert) : convert(o.material);
    if ((o.material.name || '').toLowerCase().startsWith('cornea')) o.castShadow = false;
  });
  return [...map.values()];
}

export function upgradeEnvironment(root, anisotropy) {
  const seen = new Set();
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.castShadow = o.receiveShadow = true;
    for (const m of [].concat(o.material)) {
      if (seen.has(m)) continue;
      seen.add(m);
      for (const k of ['map', 'normalMap', 'roughnessMap']) if (m[k]) m[k].anisotropy = anisotropy;
      if (m.isMeshStandardMaterial && !m.transparent) hook(m, 'env', (s) => writeGloss(s, 'clamp(1.0 - roughnessFactor*2.5, 0.0, 1.0)'));
    }
  });
}

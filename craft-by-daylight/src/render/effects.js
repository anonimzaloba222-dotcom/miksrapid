// Небо, отражения, дождь, пул ламп и качество картинки.
import * as THREE from 'three';

export const QUALITY = {
  low: { level: 0, scale: 0.62, shadow: 0, lights: 3, rain: 500 },
  medium: { level: 1, scale: 0.8, shadow: 1024, lights: 5, rain: 1400 },
  high: { level: 2, scale: 1, shadow: 2048, lights: 8, rain: 2600 },
};

export function makeEnvironment(renderer) {
  const s = new THREE.Scene();
  s.background = new THREE.Color(0x1a2540);
  const quad = (color, k, x, y, z, size) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k) }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m);
  };
  quad(0xbcd0ff, 4, 4, 8, 3, 3);
  quad(0xffa050, 3, -9, 1, 2, 1.6); quad(0xffa050, 3, 7, 0.5, -7, 1.2); quad(0x6080c0, 1.5, 0, 2, 10, 8);
  quad(0x14100c, 1, 0, -6, 0, 30);
  const pm = new THREE.PMREMGenerator(renderer);
  const tex = pm.fromScene(s, 0.04).texture;
  pm.dispose();
  return tex;
}

export function makeRain(count, inner) {
  const pos = new Float32Array(count * 6), end = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    const x = Math.random() * 30 - 15, y = Math.random() * 12, z = Math.random() * 30 - 15;
    pos.set([x, y, z, x, y, z], i * 6); end[i * 2 + 1] = 1;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('tail', new THREE.BufferAttribute(end, 1));
  const m = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: { time: { value: 0 }, center: { value: new THREE.Vector3() }, inner: { value: new THREE.Vector4(...(inner || [0, 0, 0, 0])) } },
    vertexShader: `
      uniform float time; uniform vec3 center; uniform vec4 inner; attribute float tail; varying float a;
      void main() {
        vec3 p = position;
        // капли повторяются по кругу вокруг камеры
        p.x = mod(position.x - center.x + 15.0, 30.0) - 15.0 + center.x;
        p.z = mod(position.z - center.z + 15.0, 30.0) - 15.0 + center.z;
        p.y = mod(position.y - time * 14.0, 12.0);
        a = (p.x > inner.x && p.x < inner.z && p.z > inner.y && p.z < inner.w) ? 0.0 : 1.0;
        p.y += tail * 0.45; p.x += tail * 0.05;
        gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);
      }`,
    fragmentShader: 'varying float a; void main() { if (a < 0.5) discard; gl_FragColor = vec4(0.62, 0.72, 0.9, 0.34); }',
  });
  const lines = new THREE.LineSegments(g, m);
  lines.frustumCulled = false;
  return lines;
}

// Постоянное число точечных ламп (без перекомпиляции шейдеров) переезжает к ближайшим источникам.
export class LightPool {
  constructor(scene, n) {
    this.lights = Array.from({ length: n }, () => { const l = new THREE.PointLight(0xffa860, 0, 13, 1.6); scene.add(l); return l; });
    this.sorted = [];
  }
  update(sources, focus, time) {
    const s = this.sorted; s.length = 0;
    for (const src of sources) if (src.k > 0) s.push(src);
    s.sort((a, b) => a.pos.distanceToSquared(focus) - b.pos.distanceToSquared(focus));
    this.lights.forEach((l, i) => {
      const src = s[i];
      if (!src) { l.intensity = 0; return; }
      l.position.copy(src.pos); l.color.setHex(src.color);
      // дальние гаснут плавно, чтобы переезд лампы не бросался в глаза
      const fade = Math.max(0, Math.min(1, (20 - Math.sqrt(src.pos.distanceToSquared(focus))) / 6));
      l.intensity = 11 * src.k * fade * (1 + Math.sin(time * 9 + i * 7) * 0.05);
    });
  }
}

import * as THREE from 'three';
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js';
import { upgradeEnvironment } from './materials.js';

const HM = 1024, EXTENT = 32, CLIP = 0.75; // heightmap resolution, metres, ignore geometry above this

export class Environment {
  constructor(renderer, scene) {
    this.renderer = renderer;
    this.scene = scene;
    this.colliders = [];
    this.interactables = [];
    this.spawn = { pos: new THREE.Vector3(), yaw: 0 };
    this.exposure = 1;
    this.heights = null;
    this.sunDir = new THREE.Vector3(0.4, 0.55, 0.6).normalize();
  }

  async load(loader, base, warn) {
    let info = {};
    try { info = await (await fetch(base + 'env.json')).json(); } catch (e) { warn('env.json missing', e); }
    const sun = info.sun || {};
    if (sun.dir) this.sunDir.fromArray(sun.dir).normalize();
    this.exposure = info.exposure ?? 1;
    if (info.spawn) { this.spawn.pos.fromArray(info.spawn.pos); this.spawn.yaw = info.spawn.yaw || 0; }
    this.colliders = (info.colliders || []).map((c) => new THREE.Box3(new THREE.Vector3(c[0], c[1], c[2]), new THREE.Vector3(c[3], c[4], c[5])));

    this.sun = new THREE.DirectionalLight(new THREE.Color().fromArray(sun.color || [1, 0.85, 0.65]), sun.intensity ?? 4);
    this.sun.castShadow = true;
    const s = this.sun.shadow;
    s.camera.left = s.camera.bottom = -11; s.camera.right = s.camera.top = 11;
    s.camera.near = 1; s.camera.far = 80;
    s.bias = -0.00012; s.normalBias = 0.012; s.radius = 2.5;
    this.scene.add(this.sun, this.sun.target);

    try {
      const sky = await new HDRLoader().loadAsync(base + (info.sky || 'sky.hdr'));
      sky.mapping = THREE.EquirectangularReflectionMapping;
      // The sun is an analytic light: clamp its disc out of the image-based lighting.
      const ibl = sky.clone();
      const d = sky.image.data.slice();
      const limit = d instanceof Uint16Array ? THREE.DataUtils.toHalfFloat(24) : 24;
      for (let i = 0; i < d.length; i++) if (d[i] > limit) d[i] = limit;
      ibl.image = { data: d, width: sky.image.width, height: sky.image.height };
      ibl.needsUpdate = true;
      const pmrem = new THREE.PMREMGenerator(this.renderer);
      this.scene.environment = pmrem.fromEquirectangular(ibl).texture;
      this.scene.background = sky;
      pmrem.dispose(); ibl.dispose();
    } catch (e) {
      warn('sky missing', e);
      this.scene.background = new THREE.Color(0.5, 0.55, 0.62);
      this.scene.add(new THREE.HemisphereLight(0x8fa4c0, 0x3a3026, 1.6));
    }

    try {
      const gltf = await loader.loadAsync(base + 'env.glb');
      this.root = gltf.scene;
      upgradeEnvironment(this.root, this.renderer.capabilities.getMaxAnisotropy());
      this.scene.add(this.root);
    } catch (e) {
      warn('env.glb missing', e);
      this.root = new THREE.Mesh(new THREE.PlaneGeometry(40, 40).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x5a554c, roughness: 0.9 }));
      this.root.receiveShadow = true;
      this.scene.add(this.root);
    }
    this.root.updateMatrixWorld(true);

    for (const def of info.interactables || []) {
      const node = def.node ? this.root.getObjectByName(THREE.PropertyBinding.sanitizeNodeName(def.node)) : null;
      const item = { ...def, node, pos: new THREE.Vector3().fromArray(def.pos), done: false, collider: null };
      if (node) {
        item.home = { parent: node.parent, position: node.position.clone(), quaternion: node.quaternion.clone(), scale: node.scale.clone() };
        if (def.type === 'door') {
          const box = new THREE.Box3().setFromObject(node);
          const c = box.getCenter(new THREE.Vector3());
          item.collider = this.colliders.find((b) => b.containsPoint(c) && b.getSize(new THREE.Vector3()).length() < box.getSize(new THREE.Vector3()).length() * 1.6) || null;
        }
      }
      this.interactables.push(item);
    }
    // keep the survivor inside the built area (at most the 24 m block of the contract)
    this.bounds = new THREE.Box3().setFromObject(this.root);
    this.bounds.min.max(new THREE.Vector3(-12, -10, -12));
    this.bounds.max.min(new THREE.Vector3(12, 50, 12));
    this.bakeHeights();
  }

  /** Top-down depth render of everything below CLIP, used for feet and movement. */
  bakeHeights() {
    const r = this.renderer;
    const cam = new THREE.OrthographicCamera(-EXTENT / 2, EXTENT / 2, EXTENT / 2, -EXTENT / 2, 0, CLIP + 3);
    cam.position.set(this.spawn.pos.x, CLIP, this.spawn.pos.z);
    cam.up.set(0, 0, -1);
    cam.lookAt(cam.position.x, -10, cam.position.z);
    cam.updateMatrixWorld();
    const rt = new THREE.WebGLRenderTarget(HM, HM, { type: THREE.FloatType });
    const mat = new THREE.ShaderMaterial({
      vertexShader: 'varying float h; void main(){ vec4 w = modelMatrix*vec4(position,1.0); h = w.y; gl_Position = projectionMatrix*viewMatrix*w; }',
      fragmentShader: 'varying float h; void main(){ gl_FragColor = vec4(h,0.0,0.0,1.0); }',
      side: THREE.DoubleSide,
    });
    const tmp = new THREE.Scene();
    const parent = this.root.parent;
    const hidden = [];
    for (const i of this.interactables) if (i.node?.visible) { i.node.visible = false; hidden.push(i.node); }
    tmp.add(this.root);
    tmp.overrideMaterial = mat;
    r.setRenderTarget(rt);
    r.setClearColor(0x000000, 0);
    r.clear();
    r.render(tmp, cam);
    const px = new Float32Array(HM * HM * 4);
    r.readRenderTargetPixels(rt, 0, 0, HM, HM, px);
    this.heights = new Float32Array(HM * HM);
    for (let i = 0; i < HM * HM; i++) this.heights[i] = px[i * 4 + 3] > 0 ? px[i * 4] : 0;
    this.hmCenter = cam.position.clone();
    parent.add(this.root);
    for (const n of hidden) n.visible = true;
    r.setRenderTarget(null);
    rt.dispose(); mat.dispose();
  }

  heightAt(x, z) {
    if (!this.heights) return 0;
    const u = Math.floor(((x - this.hmCenter.x) / EXTENT + 0.5) * HM);
    const v = Math.floor((0.5 - (z - this.hmCenter.z) / EXTENT) * HM);
    if (u < 0 || v < 0 || u >= HM || v >= HM) return 0;
    return this.heights[v * HM + u];
  }

  /** Walkable height under (x,z) that a foot currently at footY can step onto. */
  groundAt(x, z, footY, step = 0.4) {
    let h = this.heightAt(x, z);
    if (h > footY + step) h = footY;
    return h;
  }

  /** Push a vertical capsule out of the colliders (XZ only). */
  resolve(pos, radius, height) {
    const lo = this.bounds.min, hi = this.bounds.max;
    pos.x = Math.min(Math.max(pos.x, lo.x + radius), hi.x - radius);
    pos.z = Math.min(Math.max(pos.z, lo.z + radius), hi.z - radius);
    for (const b of this.colliders) {
      if (b.max.y <= pos.y + 0.35 || b.min.y >= pos.y + height) continue;
      const cx = Math.max(b.min.x, Math.min(pos.x, b.max.x)), cz = Math.max(b.min.z, Math.min(pos.z, b.max.z));
      let dx = pos.x - cx, dz = pos.z - cz;
      const d2 = dx * dx + dz * dz;
      if (d2 >= radius * radius) continue;
      if (d2 > 1e-8) {
        const d = Math.sqrt(d2);
        pos.x = cx + dx / d * radius; pos.z = cz + dz / d * radius;
      } else {
        const opts = [[b.min.x - radius - pos.x, 0], [b.max.x + radius - pos.x, 0], [0, b.min.z - radius - pos.z], [0, b.max.z + radius - pos.z]];
        opts.sort((a, c) => Math.abs(a[0] + a[1]) - Math.abs(c[0] + c[1]));
        pos.x += opts[0][0]; pos.z += opts[0][1];
      }
    }
  }

  /** Fraction of the segment a->b that is free of colliders. */
  rayFree(a, b) {
    const dir = b.clone().sub(a), len = dir.length();
    const ray = new THREE.Ray(a, dir.divideScalar(len || 1)), hit = new THREE.Vector3();
    let best = len;
    for (const box of this.colliders) if (!box.containsPoint(a) && ray.intersectBox(box, hit)) best = Math.min(best, Math.max(0, a.distanceTo(hit) - 0.15));
    return len ? best / len : 1;
  }

  /** Keep the shadow frustum around the subject, snapped to texels to avoid shimmer. */
  updateSun(focus) {
    const s = this.sun.shadow, texel = (s.camera.right - s.camera.left) / s.mapSize.x;
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), this.sunDir);
    const p = focus.clone().applyQuaternion(q.clone().invert());
    p.x = Math.round(p.x / texel) * texel; p.y = Math.round(p.y / texel) * texel;
    p.applyQuaternion(q);
    this.sun.target.position.copy(p);
    this.sun.position.copy(p).addScaledVector(this.sunDir, 40);
  }

  setShadowSize(size) {
    const s = this.sun.shadow;
    if (s.mapSize.x === size) return;
    s.mapSize.set(size, size);
    s.map?.dispose();
    s.map = null;
  }
}

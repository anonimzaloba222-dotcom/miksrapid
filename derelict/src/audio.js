// Everything is synthesised: footsteps, clothing, breathing, wind, city, birds, drips.
export class Sound {
  constructor() { this.ctx = null; this.muted = false; }

  start() {
    if (this.ctx) { if (this.ctx.state !== 'running') this.ctx.resume(); return; }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    const ctx = this.ctx = new AC();
    this.master = ctx.createGain();
    this.master.gain.value = this.muted ? 0 : 0.8;
    const comp = ctx.createDynamicsCompressor();
    this.master.connect(comp); comp.connect(ctx.destination);

    // small hard room reverb
    this.verb = ctx.createConvolver();
    const n = Math.floor(ctx.sampleRate * 1.1), ir = ctx.createBuffer(2, n, ctx.sampleRate);
    for (let c = 0; c < 2; c++) {
      const d = ir.getChannelData(c);
      let lp = 0;
      for (let i = 0; i < n; i++) { lp += 0.35 * ((Math.random() * 2 - 1) - lp); d[i] = lp * Math.pow(1 - i / n, 3.2); }
    }
    this.verb.buffer = ir;
    const wet = ctx.createGain(); wet.gain.value = 0.32;
    this.verb.connect(wet).connect(this.master);

    this.white = this.noise(2, 'white');
    this.brown = this.noise(6, 'brown');

    // wind through the broken windows
    this.wind = [[320, 0.9, 0.09, -0.7], [760, 3.5, 0.022, 0.5]].map(([f, q, g, pan]) => {
      const src = this.loop(this.white), bp = this.filter('bandpass', f, q), gain = ctx.createGain(), pn = ctx.createStereoPanner();
      gain.gain.value = g; pn.pan.value = pan;
      src.connect(bp).connect(gain).connect(pn).connect(this.master);
      return { bp, gain, pn, f, g };
    });
    // distant city
    const city = this.loop(this.brown), lp = this.filter('lowpass', 210, 0.4), cg = ctx.createGain();
    cg.gain.value = 0.11;
    city.connect(lp).connect(cg).connect(this.master);
    this.nextBird = 1; this.nextDrip = 2.5; this.nextCity = 8; this.lastBreath = 0;
  }

  setMuted(m) { this.muted = m; if (this.ctx) this.master.gain.value = m ? 0 : 0.8; }

  noise(seconds, kind) {
    const ctx = this.ctx, n = Math.floor(ctx.sampleRate * seconds), buf = ctx.createBuffer(1, n, ctx.sampleRate), d = buf.getChannelData(0);
    let last = 0;
    for (let i = 0; i < n; i++) {
      const w = Math.random() * 2 - 1;
      if (kind === 'brown') { last = (last + 0.02 * w) / 1.02; d[i] = last * 3.5; } else d[i] = w;
    }
    return buf;
  }
  loop(buffer) { const s = this.ctx.createBufferSource(); s.buffer = buffer; s.loop = true; s.start(0, Math.random() * buffer.duration); return s; }
  filter(type, f, q = 0.7) { const n = this.ctx.createBiquadFilter(); n.type = type; n.frequency.value = f; n.Q.value = q; return n; }

  send(node, verb) {
    node.connect(this.master);
    if (verb > 0) { const v = this.ctx.createGain(); v.gain.value = verb; node.connect(v).connect(this.verb); }
  }

  burst({ at = 0, dur = 0.08, type = 'bandpass', f = 1000, q = 1, gain = 0.3, attack = 0.003, verb = 0.5, pan = 0, buf = this.white }) {
    const ctx = this.ctx, t = ctx.currentTime + at;
    const s = ctx.createBufferSource(); s.buffer = buf;
    const fl = this.filter(type, f, q), g = ctx.createGain(), p = ctx.createStereoPanner();
    g.gain.setValueAtTime(0.0001, t);
    g.gain.linearRampToValueAtTime(gain, t + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, t + attack + dur);
    p.pan.value = pan;
    s.connect(fl).connect(g).connect(p);
    this.send(p, verb);
    s.start(t, Math.random() * Math.max(0, buf.duration - dur - 0.1), dur + attack + 0.05);
  }

  tone({ at = 0, f0, f1 = f0, dur = 0.1, gain = 0.05, pan = 0, verb = 0.4, type = 'sine' }) {
    const ctx = this.ctx, t = ctx.currentTime + at;
    const o = ctx.createOscillator(), g = ctx.createGain(), p = ctx.createStereoPanner();
    o.type = type;
    o.frequency.setValueAtTime(f0, t);
    o.frequency.exponentialRampToValueAtTime(f1, t + dur);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.linearRampToValueAtTime(gain, t + Math.min(0.02, dur * 0.3));
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    p.pan.value = pan;
    o.connect(g).connect(p);
    this.send(p, verb);
    o.start(t); o.stop(t + dur + 0.05);
  }

  footstep(surface, force) {
    if (!this.ctx || this.muted) return;
    const r = () => Math.random(), v = 0.55 * force, pan = (this.side = !this.side) ? 0.15 : -0.15;
    const grains = (count, fLo, fHi, g, spread = 0.11) => {
      for (let i = 0; i < count; i++) this.burst({ at: r() * spread, dur: 0.008 + r() * 0.025, f: fLo + r() * (fHi - fLo), q: 2 + r() * 4, gain: g * v * (0.3 + r()), pan, verb: 0.3 });
    };
    this.burst({ dur: 0.09, type: 'lowpass', f: 190 + r() * 80, gain: 0.9 * v, pan, buf: this.brown, verb: 0.3 }); // heel
    this.burst({ at: 0.045, dur: 0.05, type: 'lowpass', f: 700, gain: 0.18 * v, pan });
    if (surface === 'glass') { grains(12, 3000, 9000, 0.22, 0.16); grains(4, 1500, 3000, 0.2); for (let i = 0; i < 3; i++) this.tone({ at: r() * 0.12, f0: 3500 + r() * 4000, dur: 0.06, gain: 0.025 * v, pan }); }
    else if (surface === 'wood') {
      this.tone({ f0: 130 + r() * 30, f1: 80, dur: 0.11, gain: 0.3 * v, type: 'triangle', pan });
      if (r() < 0.3) this.tone({ at: 0.05, f0: 300 + r() * 200, f1: 420 + r() * 300, dur: 0.25, gain: 0.018 * v, type: 'sawtooth', pan }); // creak
      grains(4, 900, 2600, 0.12);
    } else if (surface === 'litter') { grains(10, 1800, 6000, 0.14, 0.17); this.burst({ dur: 0.18, f: 3200, q: 0.8, gain: 0.1 * v, pan }); }
    else if (surface === 'metal') { this.tone({ f0: 620 + r() * 200, f1: 560, dur: 0.3, gain: 0.07 * v, type: 'triangle', pan }); grains(4, 2000, 5000, 0.1); }
    else if (surface === 'grit') grains(13, 900, 5500, 0.2, 0.15);
    else grains(7, 1400, 5000, 0.11);
    // clothing and kit
    this.burst({ at: 0.02 + r() * 0.05, dur: 0.16, f: 2200 + r() * 1500, q: 0.6, gain: 0.035 * force, attack: 0.05, verb: 0.1, pan: -pan });
    if (r() < 0.25) this.burst({ at: 0.03, dur: 0.02, f: 4200, q: 9, gain: 0.07 * force, verb: 0.1, pan: 0.3 });
  }

  update(time, { exertion = 0, breathPhase = 0, yaw = 0, turnRate = 0 }) {
    const ctx = this.ctx;
    if (!ctx || ctx.state !== 'running') return;
    const gust = 0.55 + 0.45 * Math.sin(time * 0.21) * Math.sin(time * 0.077 + 1.3) + 0.2 * Math.sin(time * 0.9);
    this.wind.forEach((w, i) => {
      w.gain.gain.setTargetAtTime(w.g * Math.max(0.05, gust), ctx.currentTime, 0.4);
      w.bp.frequency.setTargetAtTime(w.f * (0.8 + 0.45 * gust), ctx.currentTime, 0.5);
      w.pn.pan.setTargetAtTime(Math.sin(yaw + i * 2.4) * 0.6, ctx.currentTime, 0.1);
    });
    const br = Math.floor(breathPhase / Math.PI);
    if (br !== this.lastBreath) {
      this.lastBreath = br;
      const inhale = br % 2 === 0;
      this.burst({ dur: inhale ? 0.55 : 0.75, attack: 0.25, f: inhale ? 1500 : 850, q: 1.1, gain: 0.012 + 0.07 * exertion, verb: 0.05 });
    }
    if (Math.abs(turnRate) > 1.8 && time > (this.nextRustle || 0)) {
      this.nextRustle = time + 0.3;
      this.burst({ dur: 0.2, attack: 0.07, f: 2600, q: 0.5, gain: 0.03, verb: 0.1 });
    }
    if (time > this.nextBird) {
      this.nextBird = time + 1.5 + Math.random() * 7;
      const pan = -0.8 + Math.random() * 1.6, base = 2800 + Math.random() * 2200, n = 1 + Math.floor(Math.random() * 5);
      for (let i = 0; i < n; i++) this.tone({ at: i * (0.09 + Math.random() * 0.05), f0: base * (1 + Math.random() * 0.2), f1: base * (0.75 + Math.random() * 0.4), dur: 0.07, gain: 0.012, pan });
    }
    if (time > this.nextDrip) {
      this.nextDrip = time + 2 + Math.random() * 6;
      this.tone({ f0: 900 + Math.random() * 500, f1: 1900 + Math.random() * 800, dur: 0.055, gain: 0.04, pan: Math.random() - 0.5, verb: 1.4 });
    }
    if (time > this.nextCity) {
      this.nextCity = time + 12 + Math.random() * 25;
      const pan = Math.random() * 1.6 - 0.8;
      if (Math.random() < 0.5) { this.tone({ f0: 392, dur: 0.5, gain: 0.006, type: 'square', pan, verb: 1 }); this.tone({ f0: 494, dur: 0.5, gain: 0.005, type: 'square', pan, verb: 1 }); }
      else for (let i = 0; i < 6; i++) this.tone({ at: i * 0.9, f0: i % 2 ? 760 : 640, f1: i % 2 ? 640 : 760, dur: 0.95, gain: 0.0045, pan, verb: 1.2 });
    }
  }
}

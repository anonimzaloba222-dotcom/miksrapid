// Все звуки синтезируются в WebAudio: файлов нет, работает офлайн.
let ctx = null, master = null, noiseBuf = null, rainGain = null, rainOn = false;
export const volume = { value: 0.8 };

export function unlockAudio() {
  if (!ctx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    ctx = new AC();
    master = ctx.createGain(); master.connect(ctx.destination);
    noiseBuf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const d = noiseBuf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    const src = ctx.createBufferSource(); src.buffer = noiseBuf; src.loop = true;
    const f = ctx.createBiquadFilter(); f.type = 'bandpass'; f.frequency.value = 2400; f.Q.value = 0.35;
    rainGain = ctx.createGain(); rainGain.gain.value = 0;
    src.connect(f).connect(rainGain).connect(master); src.start();
  }
  if (ctx.state === 'suspended') ctx.resume();
  master.gain.value = volume.value;
  if (rainOn) rainGain.gain.value = 0.09;
}
export function setVolume(v) { volume.value = v; if (master) master.gain.value = v; }
export function setRain(on) { rainOn = on; if (rainGain) rainGain.gain.setTargetAtTime(on ? 0.09 : 0, ctx.currentTime, 0.5); }
export function suspendAudio() { ctx?.suspend(); }

function tone(freq, dur, type = 'sine', gain = 0.3, to = null, delay = 0) {
  if (!ctx) return;
  const t = ctx.currentTime + delay, o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type; o.frequency.setValueAtTime(freq, t);
  if (to) o.frequency.exponentialRampToValueAtTime(to, t + dur);
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(gain, t + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g).connect(master); o.start(t); o.stop(t + dur + 0.02);
}
function noise(dur, freq, gain = 0.3, type = 'lowpass', delay = 0) {
  if (!ctx) return;
  const t = ctx.currentTime + delay, s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
  s.buffer = noiseBuf; f.type = type; f.frequency.value = freq;
  g.gain.setValueAtTime(gain, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  s.connect(f).connect(g).connect(master); s.start(t, Math.random()); s.stop(t + dur);
}

export const sfx = {
  click: () => tone(520, 0.08, 'triangle', 0.15),
  heartbeat: (k) => { tone(58, 0.14, 'sine', 0.5 * k); tone(50, 0.16, 'sine', 0.35 * k, null, 0.17); },
  step: (k = 1) => noise(0.07, 420, 0.12 * k),
  generator: (k) => { tone(70 + Math.random() * 25, 0.16, 'sawtooth', 0.07 * k); noise(0.05, 1500, 0.05 * k, 'bandpass'); },
  thunder: () => { noise(2.6, 190, 0.8, 'lowpass', 0.35); noise(1.2, 700, 0.25, 'lowpass', 0.3); },
  swing: () => noise(0.22, 1800, 0.25, 'bandpass'),
  hit: () => { noise(0.25, 900, 0.6); tone(420, 0.5, 'sawtooth', 0.18, 180, 0.04); },
  down: () => { noise(0.4, 500, 0.6); tone(360, 0.9, 'sawtooth', 0.2, 110, 0.05); },
  hooked: () => { tone(900, 0.7, 'square', 0.1, 140); noise(0.5, 3000, 0.3, 'highpass'); tone(48, 1.6, 'sine', 0.6, 30, 0.1); },
  drop: () => { noise(0.5, 380, 0.9); tone(90, 0.3, 'triangle', 0.5, 40); },
  break: () => { for (let i = 0; i < 4; i++) noise(0.14, 700 + i * 300, 0.5, 'bandpass', i * 0.07); },
  kick: () => { tone(120, 0.4, 'square', 0.2, 40); noise(0.3, 1200, 0.3); },
  skill: () => { tone(880, 0.12, 'triangle', 0.3); tone(1320, 0.14, 'triangle', 0.22, null, 0.08); },
  skillOk: () => tone(1500, 0.12, 'sine', 0.25),
  boom: () => { noise(0.9, 800, 0.9); tone(130, 0.8, 'sawtooth', 0.3, 35); },
  genDone: () => { [220, 330, 440, 660].forEach((f, i) => tone(f, 0.9, 'triangle', 0.18, null, i * 0.1)); },
  power: () => { tone(110, 2.2, 'sawtooth', 0.25, 330); tone(220, 2.2, 'square', 0.08, 660); },
  gate: () => { noise(1.4, 500, 0.5); tone(60, 1.4, 'sawtooth', 0.2, 90); },
  escaped: () => { [392, 523, 659, 784].forEach((f, i) => tone(f, 0.7, 'sine', 0.2, null, i * 0.12)); },
  death: () => { tone(160, 2.4, 'sawtooth', 0.25, 40); noise(1.6, 300, 0.5); },
};

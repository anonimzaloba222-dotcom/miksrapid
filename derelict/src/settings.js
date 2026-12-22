// In-game graphics menu: presets plus individual parameters, remembered between launches.
import { QUALITY } from './renderer.js';

const KEY = 'derelict-gfx-15';   // new key: everyone starts again on the fast default
const PRESETS = {
  auto: { label: 'Авто' },
  min: { label: 'Минимум (слабый)', res: 0.65, sharp: 1.5, autoRes: true, fps: 60, shadows: 'baked', shafts: 0, motes: 0, ao: 0, bloom: 3, tex: 512, light: 2048, lite: true, aa: false },
  perf: { label: 'Перформанс', res: 0.65, sharp: 2.25, autoRes: true, fps: 60, shadows: 'baked', shafts: 6, motes: 200, ao: 0, bloom: 3, tex: 512, light: 2048, lite: false, aa: true },
  balance: { label: 'Баланс', res: 0.85, sharp: 2.25, autoRes: true, fps: 60, shadows: 'baked', shafts: 10, motes: 600, ao: 0, bloom: 5, tex: 1024, light: 4096, lite: false, aa: true },
  quality: { label: 'Качество', res: 1, sharp: 2, autoRes: true, fps: 60, shadows: 'baked', shafts: 14, motes: 900, ao: 10, bloom: 6, tex: 1024, light: 4096, lite: false, aa: true },
  ultra: { label: 'Ультра', res: 1, sharp: 3, autoRes: false, fps: 0, shadows: 'soft', shafts: 32, motes: 3000, ao: 14, bloom: 7, tex: 1024, light: 4096, lite: false, aa: true },
};
const onOff = [[true, 'вкл'], [false, 'выкл']];
// [key, title, [[value, text]...], needs restart]
const ROWS = [
  ['lite', 'Упрощённые материалы', onOff],
  ['aa', 'Сглаживание', onOff],
  ['res', 'Разрешение', [[0.4, '40%'], [0.5, '50%'], [0.65, '65%'], [0.85, '85%'], [1, '100%']]],
  ['sharp', 'Плотность пикселей', [[1.5, 'низкая'], [2, 'высокая'], [2.25, 'очень высокая'], [3, 'макс']]],
  ['autoRes', 'Авто-разрешение', onOff],
  ['fps', 'Лимит FPS', [[30, '30'], [60, '60'], [90, '90'], [120, '120'], [0, 'нет']]],
  ['shadows', 'Тени', [['baked', 'быстрые'], ['soft', 'мягкие']]],
  ['shafts', 'Лучи света', [[0, 'выкл'], [6, 'низко'], [10, 'средне'], [18, 'высоко'], [32, 'ультра']]],
  ['motes', 'Пылинки', [[0, 'выкл'], [200, 'мало'], [600, 'средне'], [1400, 'много'], [3000, 'макс']]],
  ['ao', 'Затенение углов', [[0, 'выкл'], [10, 'вкл'], [14, 'ультра']]],
  ['bloom', 'Свечение', [[3, 'слабое'], [5, 'среднее'], [7, 'сильное']]],
  ['bright', 'Яркость', [[-0.6, 'темнее'], [0, 'норма'], [0.5, 'ярче'], [1, 'очень ярко']]],
  ['bodycam', 'Эффект бодикамеры', onOff],
  ['showFps', 'Счётчик FPS', onOff],
  ['tex', 'Текстуры', [[512, '512'], [1024, '1024']], true],
  ['light', 'Качество освещения', [[2048, '2K'], [4096, '4K']], true],
];

export function loadSettings() {
  try { return { preset: 'auto', bright: 0, bodycam: true, showFps: true, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; }
  catch { return { preset: 'auto', bright: 0, bodycam: true, showFps: true }; }
}
export function clearSettings() { try { localStorage.removeItem(KEY); } catch { /* storage disabled */ } }

// sizes that only take effect when assets are loaded
export function assetLimits(s, limits) {
  const out = { ...limits };
  if (s.tex) out.texSize = s.tex;
  if (s.light) { out.lightmapSize = s.light; out.decalSize = s.light; }
  return out;
}

// apply(s, qualityName) is called at start and after every change
export function initSettings(s, baseQuality, apply) {
  const base = QUALITY[baseQuality];
  const current = () => ({ res: base.maxScale, sharp: base.dpr, autoRes: true, fps: 60, shadows: base.bakeSun ? 'baked' : 'soft',
    shafts: base.vol, motes: base.motes, ao: base.ao, lite: !!base.lite, aa: true, bloom: base.bloom, tex: base.texSize, light: base.lightmapSize, ...s });
  const loaded = current();
  const run = () => {
    let name = baseQuality;
    const custom = ['aa', 'lite', 'res', 'sharp', 'shadows', 'shafts', 'motes', 'ao', 'bloom'].some(k => s[k] !== undefined);
    if (custom) {
      const v = current(), soft = v.shadows === 'soft';
      QUALITY.custom = { ...base, name: 'custom', dpr: v.sharp, maxScale: v.res, minScale: v.res >= 1 ? 0.85 : 0.7, maxPixels: 1e7,
        lite: v.lite, noTaa: !v.aa, noVol: v.shafts === 0, bakeSun: !soft, pcf: soft ? 16 : 5, blocker: soft ? 10 : 3, shadow: soft ? 4096 : 3072,
        vol: Math.max(1, v.shafts), motes: v.motes, ao: v.ao, bloom: v.bloom };
      name = 'custom';
    }
    apply(current(), name);
  };

  const css = document.createElement('style');
  css.textContent = `#gfxBtn{position:fixed;z-index:7;left:50%;transform:translateX(-50%);top:calc(8px + env(safe-area-inset-top,0px));font:12px ui-monospace,monospace;letter-spacing:.12em;color:#eee;background:#000a;border:1px solid #fff5;border-radius:16px;padding:7px 14px}
#gfx{position:fixed;z-index:8;right:0;top:0;bottom:0;width:min(440px,100%);display:none;overflow:auto;touch-action:pan-y;background:#0c0a08ee;color:#e8e0d0;padding:12px 14px calc(20px + env(safe-area-inset-bottom,0px));font:13px ui-monospace,monospace}
#gfx h3{margin:10px 0 6px;font-size:12px;opacity:.65;font-weight:400}
#gfx button{font:inherit;color:#eee;background:#ffffff14;border:1px solid #ffffff30;border-radius:6px;padding:8px 10px;margin:0 6px 6px 0}
#gfx button.on{background:#e8a951;color:#140d05;border-color:#e8a951}
#fps{font-size:18px;color:#8dff8a;margin-bottom:2px}
#touch button.small{top:calc(76px + env(safe-area-inset-top,0px)) !important}`;
  document.head.append(css);
  const make = (tag, attrs, text) => Object.assign(document.createElement(tag), attrs, text === undefined ? {} : { textContent: text });
  const panel = make('div', { id: 'gfx' });
  const open = make('button', { id: 'gfxBtn' }, '⚙ ГРАФИКА');
  document.body.append(open, panel);
  open.addEventListener('click', () => { draw(); panel.style.display = panel.style.display === 'block' ? 'none' : 'block'; });

  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* storage disabled */ } };
  const draw = () => {
    const v = current(), scroll = panel.scrollTop;
    const button = (text, on, fn) => {
      const b = make('button', { className: on ? 'on' : '' }, text);
      b.addEventListener('click', fn);
      return b;
    };
    panel.replaceChildren(button('✕ Закрыть', false, () => { panel.style.display = 'none'; }), make('h3', {}, 'Пресет'));
    for (const [id, p] of Object.entries(PRESETS)) {
      panel.append(button(p.label, s.preset === id, () => {
        const { label, ...values } = p;
        delete s.lite; delete s.aa;
        for (const [k] of ROWS) if (k !== 'bright' && k !== 'bodycam' && k !== 'showFps') delete s[k];
        Object.assign(s, values, { preset: id });
        save(); run(); draw();
      }));
    }
    if ((v.tex !== loaded.tex) || (v.light !== loaded.light)) {
      panel.append(make('h3', {}, 'Текстуры и освещение изменятся после перезапуска'),
        button('Перезапустить сейчас', true, () => location.reload()));
    }
    for (const [key, title, options, restart] of ROWS) {
      panel.append(make('h3', {}, title + (restart ? ' (после перезапуска)' : '')));
      for (const [value, text] of options) {
        panel.append(button(text, v[key] === value, () => {
          s[key] = value; s.preset = 'custom';
          save();
          if (!restart) run();
          draw();
        }));
      }
    }
    panel.scrollTop = scroll;
  };

  const fps = make('div', { id: 'fps' });
  document.querySelector('#hud .tr').prepend(fps);
  let frames = 0, since = performance.now();
  run();
  // call once per rendered frame
  return now => {
    frames++;
    if (now - since < 500) return;
    fps.textContent = current().showFps ? `${Math.round(frames * 1000 / (now - since))} FPS` : '';
    frames = 0; since = now;
  };
}

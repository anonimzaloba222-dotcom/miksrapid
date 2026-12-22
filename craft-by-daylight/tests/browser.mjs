// Проверка в браузере с сенсорным экраном: node tests/browser.mjs [каталог для снимков]
import { createRequire } from 'node:module';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join } from 'node:path';
import assert from 'node:assert/strict';
const require = createRequire(import.meta.url);
let playwright;
try { playwright = require('playwright'); } catch { playwright = require(process.env.PLAYWRIGHT_PATH || '/usr/local/lib/node_modules/playwright'); }
const root = new URL('../www/', import.meta.url).pathname;
const out = process.argv[2] || new URL('../build/shots/', import.meta.url).pathname;
await (await import('node:fs/promises')).mkdir(out, { recursive: true });
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.jpg': 'image/jpeg' };
const server = createServer(async (req, res) => {
  const path = req.url.split('?')[0];
  try { const body = await readFile(join(root, path === '/' ? 'index.html' : path)); res.writeHead(200, { 'content-type': types[extname(path)] || 'text/html' }); res.end(body); } catch { res.writeHead(404); res.end(); }
}).listen(0);
const browser = await playwright.chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const context = await browser.newContext({ viewport: { width: 854, height: 394 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
await context.addInitScript((q) => { if (!localStorage.getItem('cbd.settings')) localStorage.setItem('cbd.settings', JSON.stringify({ quality: q, autoScale: false, hud: {} })); }, process.env.QUALITY || 'medium');
const page = await context.newPage();
const errors = [], external = [];
page.on('pageerror', (e) => errors.push(e.message));
page.on('console', (m) => { if ((m.type() === 'error' || m.type() === 'warning') && !m.text().includes('GPU stall due to ReadPixels')) errors.push(m.text()); });
page.on('request', (r) => { if (!r.url().startsWith(`http://localhost:${server.address().port}`) && !r.url().startsWith('data:') && !r.url().startsWith('blob:')) external.push(r.url()); });
const shot = async (name) => { await page.screenshot({ path: join(out, `${name}.png`) }); console.log('снимок', name); };
await page.goto(`http://localhost:${server.address().port}/`);
await page.waitForFunction(() => window.cbd, null, { timeout: 120000 });
await page.waitForTimeout(2500); await shot('01-lobby');
for (const t of ['perks', 'settings']) { await page.tap(`[data-tab="${t}"]`); await page.waitForTimeout(500); await shot(`02-${t}`); }
await page.tap('[data-edit-hud]'); await page.waitForTimeout(600); await shot('03-hud-editor'); await page.tap('#editor [data-done]');
await page.tap('[data-tab="play"]');

// матч выжившим
await page.tap('[data-start]');
await page.waitForTimeout(3000); await shot('04-intro');
await page.tap('#skip'); await page.waitForTimeout(1500); await shot('05-survivor');
const before = await page.evaluate(() => ({ x: window.cbd.match.me().x, y: window.cbd.match.me().y, yaw: window.cbd.match.cam.yaw }));
// настоящий мультитач: один палец на джойстике, второй крутит камеру
const cdp = await context.newCDPSession(page);
const touch = (type, points) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y, id]) => ({ x, y, id })) });
await touch('touchStart', [[120, 280, 1]]);
await touch('touchStart', [[120, 280, 1], [520, 180, 2]]);
for (let i = 1; i <= 10; i++) { await touch('touchMove', [[120, 280 - i * 6, 1], [520 + i * 6, 180, 2]]); await page.waitForTimeout(150); }
await page.waitForTimeout(2500);
const after = await page.evaluate(() => ({ x: window.cbd.match.me().x, y: window.cbd.match.me().y, yaw: window.cbd.match.cam.yaw }));
await touch('touchEnd', []);
assert.ok(Math.hypot(after.x - before.x, after.y - before.y) > 0.8, 'джойстик не двигает героя');
assert.ok(after.yaw - before.yaw > 0.15, 'второй палец не вращает камеру');
console.log('мультитач: ok');

// контекстная кнопка: ремонт генератора
await page.evaluate(() => { const g = window.cbd.match.game, s = g.survivors[0], gen = g.gens[4]; s.x = gen.x + 1.1; s.y = gen.y; g.killer.wait = 999; window.cbd.match.cam.yaw = Math.PI; });
await page.waitForTimeout(1200);
const btn = await page.locator('.tbtn-action').boundingBox();
assert.ok(btn, 'нет кнопки действия');
await touch('touchStart', [[btn.x + btn.width / 2, btn.y + btn.height / 2, 3]]);
await page.waitForTimeout(3500); await shot('06-repair');
assert.ok(await page.evaluate(() => window.cbd.match.game.gens[4].p) > 0.01, 'генератор не чинится');
await touch('touchEnd', []);
console.log('ремонт: ok');

// крюк с кат-сценой
await page.evaluate(() => { const g = window.cbd.match.game, s = g.survivors[1], k = g.killer, h = g.hooks[0]; k.wait = 0; s.state = 'carried'; k.carry = s; k.x = h.x + 1.2; k.y = h.y; g.finishKiller(k, { type: 'hook', target: h }); });
await page.waitForTimeout(2200); await shot('07-hook');
await page.evaluate(() => window.onBack()); await page.waitForTimeout(400); await shot('08-pause');
await page.tap('#pause [data-quit]');

// матч маньяком
await page.evaluate(() => { window.cbd.profile.role = 'killer'; window.cbd.startMatch(); });
await page.waitForTimeout(1500); await page.evaluate(() => window.cbd.match.skip());
await page.evaluate(() => { const g = window.cbd.match.game, s = g.survivors[0], k = g.killer; k.wait = 0; k.x = 26; k.y = 27; s.x = 26; s.y = 29; window.cbd.match.cam.yaw = Math.PI / 2; });
await page.waitForTimeout(1500); await shot('09-killer');
// конец матча и награда
const xp = await page.evaluate(() => window.cbd.profile.xp);
await page.evaluate(() => { const g = window.cbd.match.game; for (const s of g.survivors) g.kill(s); });
await page.waitForSelector('#result:not([hidden])', { timeout: 60000 }); await shot('10-result');
assert.ok(await page.evaluate(() => window.cbd.profile.xp) > xp, 'опыт не начислен');
const info = await page.evaluate(() => ({ calls: window.cbd.renderer.info.render.calls, tris: window.cbd.renderer.info.render.triangles, tex: window.cbd.renderer.info.memory.textures, geo: window.cbd.renderer.info.memory.geometries }));
console.log('рендер', info);
assert.deepEqual(external, [], 'игра обращается в сеть');
await browser.close(); server.close();
if (errors.length) { console.log('ошибки консоли:', [...new Set(errors)].slice(0, 10)); process.exit(1); }
console.log('браузерный тест пройден');

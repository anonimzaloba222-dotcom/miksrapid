const $ = id => document.getElementById(id);
const c = $('game'), g = c.getContext('2d');
const stick = $('stick'), knob = $('knob'), fix = $('fix');
const home = {x: 180, y: 465};
const holes = [[105,300,34],[265,235,40],[170,120,28]];
const keys = new Set();
let p, beacons, charge, state, last = null;
let stickId = null, fixId = null, jx = 0, jy = 0;

function releaseStick() {
  stickId = null; jx = jy = 0; knob.style.transform = '';
}
function releaseFix() {
  fixId = null; fix.classList.remove('on');
}
function release() {
  releaseStick(); releaseFix(); keys.clear();
}
function reset(saved) {
  release();
  p = {...home}; charge = 100; state = 'play'; last = null;
  beacons = [[60,80],[305,130],[70,215]].map(([x,y]) => ({x,y,v:0}));
  if (saved && saved.p) ({p, beacons, charge, state} = saved);
}
function moveStick(e) {
  const r = stick.getBoundingClientRect();
  let x = e.clientX - r.left - r.width/2, y = e.clientY - r.top - r.height/2;
  const k = Math.min(1, 40 / (Math.hypot(x,y) || 1));
  x *= k; y *= k; jx = x/40; jy = y/40;
  knob.style.transform = `translate(${x}px,${y}px)`;
}
stick.onpointerdown = e => {
  if (stickId !== null) return;
  stickId = e.pointerId; stick.setPointerCapture(stickId); moveStick(e);
};
stick.onpointermove = e => { if (e.pointerId === stickId) moveStick(e); };
stick.onpointerup = stick.onpointercancel = stick.onlostpointercapture = e => {
  if (e.pointerId === stickId) releaseStick();
};
fix.onpointerdown = e => {
  if (fixId !== null) return;
  fixId = e.pointerId; fix.setPointerCapture(fixId); fix.classList.add('on');
};
fix.onpointerup = fix.onpointercancel = fix.onlostpointercapture = e => {
  if (e.pointerId === fixId) releaseFix();
};
onkeydown = e => {
  if (e.code.startsWith('Arrow') || e.code === 'Space') e.preventDefault();
  keys.add(e.code);
};
onkeyup = e => keys.delete(e.code);
onblur = release;
oncontextmenu = e => e.preventDefault();
document.onvisibilitychange = () => { release(); last = null; };
$('restart').onclick = e => { reset(); e.currentTarget.blur(); };

const near = (a,b,r) => Math.hypot(a.x-b.x, a.y-b.y) < r;

function update(dt) {
  let x = jx + keys.has('ArrowRight') - keys.has('ArrowLeft');
  let y = jy + keys.has('ArrowDown') - keys.has('ArrowUp');
  const n = Math.max(1, Math.hypot(x,y));
  const onIce = holes.some(([hx,hy,r]) => near(p, {x:hx,y:hy}, r));
  const speed = onIce ? 60 : 105;
  p.x = Math.max(12, Math.min(348, p.x + x/n*speed*dt));
  p.y = Math.max(45, Math.min(505, p.y + y/n*speed*dt));
  if (fixId !== null || keys.has('Space'))
    for (const b of beacons)
      if (near(p,b,40)) b.v = Math.min(1, b.v + dt/3);
  const done = beacons.every(b => b.v === 1);
  const safe = near(p,home,42);
  charge = Math.max(0, Math.min(100, charge + dt*(safe ? 15 : onIce ? -5 : -2)));
  if (safe && done) state = 'win';
  else if (!charge) state = 'lose';
}
function circle(x,y,r,color) {
  g.fillStyle = color; g.beginPath(); g.arc(x,y,r,0,7); g.fill();
}
function text(s,x,y,size=14,color='#102a3d') {
  g.fillStyle = color; g.font = `bold ${size}px system-ui`;
  g.textAlign = 'center'; g.fillText(s,x,y);
}
function draw() {
  g.fillStyle = '#dcecf5'; g.fillRect(0,0,360,520);
  for (let i = 0; i < 70; i++) circle(i*137%360, i*89%520, 2, '#fff');
  for (const [x,y,r] of holes) circle(x,y,r,'#79b4d0');
  circle(home.x,home.y,42,'#a9794f');
  text('УКРЫТИЕ',home.x,home.y+28,12);
  for (const b of beacons) {
    circle(b.x,b.y,18,b.v === 1 ? '#20b978' : '#d95745');
    circle(b.x,b.y,6,'#fff4a8');
    g.fillStyle = '#456'; g.fillRect(b.x-22,b.y+23,44,6);
    g.fillStyle = '#ffad33'; g.fillRect(b.x-22,b.y+23,44*b.v,6);
  }
  circle(p.x,p.y,11,'#173b59');
  circle(p.x,p.y-3,5,'#ffc58f');
  g.fillStyle = '#102a3d'; g.fillRect(0,0,360,30);
  const count = beacons.filter(b => b.v === 1).length;
  text(`Заряд ${Math.ceil(charge)}%   Маяки ${count}/3`,180,20,14,'#fff');
  if (count === 3 && state === 'play') text('Вернитесь в укрытие!',180,52);
  if (state !== 'play') {
    g.fillStyle = '#07131fdd'; g.fillRect(0,200,360,110);
    text(state === 'win' ? 'Победа! Сигнал восстановлен' : 'Заряд иссяк',180,250,19,'#fff');
    text('Нажмите «Заново»',180,282,14,'#fff');
  }
}
function loop(t) {
  const dt = last === null ? 0 : Math.max(0, Math.min(.05, (t-last)/1000));
  last = t;
  if (state === 'play' && !document.hidden) update(dt);
  draw();
  requestAnimationFrame(loop);
}
function start(saved) {
  reset(saved);
  requestAnimationFrame(loop);
}
window.claude?.hot?.snapshot(() => ({p, beacons, charge, state}));
if (window.claude?.hot?.ready) window.claude.hot.ready(start);
else start(window.claude?.hot?.data);

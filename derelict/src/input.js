// Pointer lock, keyboard and first-class touch controls.
const STICK_R = 56;

export function bindInput({ canvas, player, onKey, onLockChange, onTouchStart, isTouch }) {
  const sens = 0.0021;
  addEventListener('keydown', e => {
    if (e.code.startsWith('Arrow') || e.code === 'Space') e.preventDefault();
    if (e.ctrlKey && e.code !== 'ControlLeft') e.preventDefault();
    player.keys.add(e.code);
    if (!e.repeat) onKey(e.code);
  });
  addEventListener('keyup', e => player.keys.delete(e.code));
  addEventListener('blur', () => { player.keys.clear(); release(); });
  addEventListener('mousemove', e => {
    if (document.pointerLockElement !== canvas) return;
    // drop the occasional giant spike some browsers emit on lock
    if (Math.abs(e.movementX) > 400 || Math.abs(e.movementY) > 400) return;
    player.look(e.movementX * sens, e.movementY * sens);
  });
  document.addEventListener('pointerlockchange', () => onLockChange(document.pointerLockElement === canvas));
  canvas.addEventListener('click', () => { if (!isTouch) lock(canvas); });

  // left half: floating virtual stick. right half: drag to look.
  const touches = new Map();
  const stick = document.getElementById('stick'), knob = document.getElementById('knob');
  const setStick = (x, y) => {
    stick.style.left = `${x}px`; stick.style.top = `${y}px`; stick.style.opacity = 1;
  };
  const idleStick = () => {
    stick.style.left = ''; stick.style.top = ''; stick.style.opacity = '';
    knob.style.left = '50%'; knob.style.top = '50%';
    player.touchMove = [0, 0];
    player.stickRun = false;
  };
  function release() { touches.clear(); idleStick(); }

  canvas.addEventListener('touchstart', e => {
    e.preventDefault();
    onTouchStart();
    for (const t of e.changedTouches) {
      const move = t.clientX < innerWidth * 0.45 && ![...touches.values()].some(s => s.move);
      touches.set(t.identifier, { x0: t.clientX, y0: t.clientY, x: t.clientX, y: t.clientY, move });
      if (move) setStick(t.clientX, t.clientY);
    }
  }, { passive: false });
  canvas.addEventListener('touchmove', e => {
    e.preventDefault();
    for (const t of e.changedTouches) {
      const s = touches.get(t.identifier);
      if (!s) continue;
      if (s.move) {
        let dx = (t.clientX - s.x0) / STICK_R, dy = (t.clientY - s.y0) / STICK_R;
        const l = Math.hypot(dx, dy);
        player.stickRun = l > 1.45 && -dy > 0.6 * l;   // shove past the rim to run
        if (l > 1) { dx /= l; dy /= l; }
        knob.style.left = `${60 + dx * STICK_R}px`; knob.style.top = `${60 + dy * STICK_R}px`;
        const dead = l < 0.12 ? 0 : 1;
        player.touchMove = [dx * dead, -dy * dead];
      } else {
        // same swipe turns the same angle on any phone: scale by screen width
        const k = 3.6 / Math.max(innerWidth, 480);
        player.look((t.clientX - s.x) * k, (t.clientY - s.y) * k);
      }
      s.x = t.clientX; s.y = t.clientY;
    }
  }, { passive: false });
  const end = e => {
    for (const t of e.changedTouches) {
      if (touches.get(t.identifier)?.move) idleStick();
      touches.delete(t.identifier);
    }
  };
  canvas.addEventListener('touchend', end);
  canvas.addEventListener('touchcancel', end);
  document.addEventListener('contextmenu', e => e.preventDefault());

  const button = (id, fn) => {
    const el = document.getElementById(id);
    el.addEventListener('pointerdown', e => { e.preventDefault(); onTouchStart(); fn(el); });
  };
  button('bRun', el => { player.touchRun = !player.touchRun; el.classList.toggle('on', player.touchRun); });
  button('bCrouch', el => { player.touchCrouch = !player.touchCrouch; el.classList.toggle('on', player.touchCrouch); });
  button('bTorch', el => { onKey('KeyF'); el.classList.toggle('on', player.torch); });
  button('bCam', () => onKey('KeyB'));
  button('bJump', () => player.jump());
  button('bView', () => onKey('KeyV'));
  button('bPause', () => { release(); onKey('Pause'); });
  // fullscreen needs a completed tap (user activation)
  document.getElementById('bFull').addEventListener('click', () => toggleFullscreen());
}

export function lock(canvas) {
  try { canvas.requestPointerLock()?.catch?.(() => {}); } catch { /* not available */ }
}

export function enterFullscreen() {
  const el = document.documentElement;
  const req = el.requestFullscreen || el.webkitRequestFullscreen;
  if (!req) return;   // iPhone Safari: add to home screen instead
  try {
    Promise.resolve(req.call(el, { navigationUI: 'hide' }))
      .then(() => screen.orientation?.lock?.('landscape'))
      .catch(() => {});
  } catch { /* refused */ }
}
function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else enterFullscreen();
}

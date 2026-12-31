"""Capture the monitor UI frame by frame.  usage: shoot_screen.py <work_dir> [--times t1,t2,...] [start end]"""
import sys, os, json, shutil
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from timeline import TL
work = sys.argv[1]
os.makedirs(f'{work}/screen', exist_ok=True)
shutil.copy(f'{HERE}/ui.html', f'{work}/ui.html')
with sync_playwright() as p:
    exe = '/opt/pw-browsers/chromium' if os.path.exists('/opt/pw-browsers/chromium') else None
    b = p.chromium.launch(executable_path=exe, args=['--use-gl=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--allow-file-access-from-files'])
    pg = b.new_page(viewport={'width':1200,'height':800}, device_scale_factor=1.5)
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(f'file://{work}/ui.html'); pg.evaluate('tl => init(tl)', TL)
    if '--times' in sys.argv:
        frames = [(f't{t}', float(t)) for t in sys.argv[sys.argv.index('--times')+1].split(',')]
    else:
        a, z = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (0, int(TL['dur']*TL['fps']))
        frames = [(f'{i:04d}', i/TL['fps']) for i in range(a, z)]
    for name, t in frames:
        pg.evaluate('t => render(t)', t)
        pg.screenshot(path=f'{work}/screen/{name}.jpg', type='jpeg', quality=95)
    if errs: print(errs[:3]); sys.exit(1)
    b.close()

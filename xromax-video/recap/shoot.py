"""usage: shoot.py <work_dir> [--times t1,t2,...]   (work_dir holds wall/ and ghost/)"""
import sys, os, shutil, glob
from multiprocessing import Pool
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))

def run(job):
    work, frames = job
    with sync_playwright() as p:
        exe = '/opt/pw-browsers/chromium' if os.path.exists('/opt/pw-browsers/chromium') else None
        b = p.chromium.launch(executable_path=exe, args=['--use-gl=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--allow-file-access-from-files'])
        pg = b.new_page(viewport={'width':1080,'height':1920})
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(f'file://{work}/recap.html')
        pg.evaluate('n => init(n)', len(glob.glob(f'{work}/ghost/g*.png')))
        for name, t in frames:
            pg.evaluate('t => render(t)', t)
            pg.screenshot(path=f'{work}/frames/{name}.jpg', type='jpeg', quality=97)
        b.close()
        if errs: raise RuntimeError(errs[:3])

if __name__ == '__main__':
    work = os.path.abspath(sys.argv[1]); os.makedirs(f'{work}/frames', exist_ok=True)
    shutil.copy(f'{HERE}/recap.html', f'{work}/recap.html')
    if '--times' in sys.argv:
        run((work, [(f't{t}', float(t)) for t in sys.argv[sys.argv.index('--times')+1].split(',')]))
    else:
        all_ = [(f'{i:04d}', i/30) for i in range(900)]
        with Pool(3) as pool: pool.map(run, [(work, all_[k::3]) for k in range(3)])

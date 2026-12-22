"""python build.py [sheet_dir] -> survivor/assets/anims.glb + anims.json (+ contact sheets and checks)"""
import json, os, sys
import numpy as np
from retarget import *
import clips, glb, check

def foot_ranges(m, loop):
    N = len(m); out = []
    for s, n in runs(m, False):
        out.append([round(s/FPS, 3), round((s+n if loop else min(s+n, N-1))/FPS, 3)])
    return out

def main():
    c = clips.build_all()
    out = os.path.join(ROOT, 'assets')
    glb.write(os.path.join(out, 'anims.glb'), c)
    for n, x in c.items():
        assert np.allclose(x['D'][:, I['Root']], np.eye(3), atol=1e-6), n + ': Root must stay at rest'
    meta = {'clips': {}}; report = {}
    for n, x in c.items():
        F = len(x['D']); e = {'loop': x['loop'], 'speed': round(x['speed'], 3), 'duration': round((F if x['loop'] else F-1)/FPS, 4),
                              'footDown': {s: foot_ranges(x['contacts'][s], x['loop']) for s in 'lr'}}
        if 'event' in x: e['event'] = round(x['event'], 3)
        if 'yawRate' in x: e['yawRate'] = round(x['yawRate'], 3)
        meta['clips'][n] = e
        m = check.metrics(x); m['take'] = x['take']; m.update(duration=e['duration'], speed=e['speed']); report[n] = m
        if len(sys.argv) > 1: check.sheet(n, x, os.path.join(sys.argv[1], n+'.png'))
    json.dump(meta, open(os.path.join(out, 'anims.json'), 'w'), separators=(',', ':'))
    for n, m in report.items():
        print(n, {k: (round(v, 2) if isinstance(v, float) else tuple(round(a, 1) for a in v) if isinstance(v, tuple) else v) for k, v in m.items()},
              meta['clips'][n].get('yawRate', ''), meta['clips'][n].get('event', ''))
    if len(sys.argv) > 1: json.dump(report, open(os.path.join(sys.argv[1], 'report.json'), 'w'))

main()

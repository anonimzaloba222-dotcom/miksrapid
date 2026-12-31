"""Final compositor: relights the path-traced layers, maps the UI onto the monitor,
moves a virtual camera with per-plane parallax and adds typography.
usage: composite.py <work_dir> [--times t1,t2,...]"""
import os, sys, json, math
import numpy as np, cv2, OpenEXR
from multiprocessing import Pool
from PIL import Image, ImageDraw, ImageFont, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from timeline import TL

cv2.setNumThreads(1)
W_OUT, H_OUT = 1080, 1920
work = sys.argv[1]
meta = json.load(open(f'{work}/desk/meta.json'))
RW, RH = meta['size']
LAYERS, GROUPS = ['wall','desk','mon','plants'], ['amb','screen','rgb','back']

def rd(p):
    v = next(iter(OpenEXR.File(p).parts[0].channels.values())).pixels
    v = np.asarray(v, np.float32)
    return v if v.ndim == 2 else np.ascontiguousarray(v[..., 2::-1])   # BGR
PASS = {}; ALPHA = {}
for L in LAYERS:
    for g in GROUPS:
        PASS[L,g] = np.clip(np.nan_to_num(rd(f'{work}/desk/{L}_{g}_0001.exr')), 0, 40)
    ALPHA[L] = np.clip(rd(f'{work}/desk/{L}_alpha_0001.exr'), 0, 1)

# ---------------------------------------------------------------- camera geometry
C = np.array(meta['cam']); R = np.array(meta['R'])
M = np.diag([1.0,-1,-1]) @ R.T                       # world -> camera (x right, y down, z forward)
f = meta['lens_px']
K = np.array([[f,0,RW/2],[0,f,RH/2],[0,0,1.0]]); Ki = np.linalg.inv(K)
PLANES = {'wall': ((0,1,0), 0.27), 'desk': ((0,0,1), 0.006), 'mon': ((0,1,0), 0.0), 'plants': ((0,1,0), -0.06)}
def plane_h(layer, t):
    n, d = PLANES[layer]; n = np.array(n, float)
    nc = M @ n; dc = d - n @ C
    return K @ (np.eye(3) - np.outer(t, nc)/dc) @ Ki

quad = np.array([p[:2] for p in meta['screen']], np.float32)
PIVOT = quad.mean(0)

ss = lambda x: (lambda c: c*c*(3-2*c))(min(1,max(0,x)))
def keys(t, ks):
    """smooth keyframes: [(time, value...)]"""
    if t <= ks[0][0]: return np.array(ks[0][1:], float)
    for a, b in zip(ks, ks[1:]):
        if t <= b[0]:
            p = ss((t-a[0])/(b[0]-a[0]))
            return np.array(a[1:], float)*(1-p) + np.array(b[1:], float)*p
    return np.array(ks[-1][1:], float)

#        time  zoom  dolly_x  dolly_y(down) dolly_z(fwd)  offset_y(out px)
CAMERA = [(0.0, 1.015, -0.050, -0.015, -0.020,   0),
          (4.5, 1.105,  0.000,  0.000,  0.045,  10),
          (5.2, 1.050,  0.000,  0.000,  0.020,   0),
          (9.3, 1.135,  0.040,  0.000,  0.060,  12),
          (10.3,1.075, -0.045,  0.005,  0.020,   0),
          (14.9,1.170,  0.010,  0.000,  0.075,  24),
          (15.6,1.075,  0.055,  0.000,  0.030,   8),
          (17.7,1.100,  0.020,  0.000,  0.045,  14),
          (18.4,1.085, -0.055,  0.000,  0.030,   8),
          (20.5,1.110, -0.020,  0.000,  0.048,  14),
          (21.2,1.070,  0.035,  0.008,  0.020,   0),
          (23.4,1.120,  0.000,  0.000,  0.055,  18),
          (24.6,1.090, -0.020,  0.000,  0.030,  20),
          (30.0,1.185,  0.012,  0.000,  0.080,  58)]

def camera(t):
    zoom, dx, dy, dz, oy = keys(t, CAMERA)
    zoom = 1.008 + (zoom-1.0)*0.55
    hx = 2.6*math.sin(t*1.7)+1.4*math.sin(t*3.9+1.3)+0.6*math.sin(t*7.3+.4)
    hy = 2.2*math.sin(t*2.1+2.0)+1.2*math.sin(t*4.7)+0.5*math.sin(t*8.1+2.2)
    rot = 0.11*math.sin(t*0.9+0.5) + 0.05*math.sin(t*2.6)
    if TL['powerOn'] <= t < TL['powerOn']+.5:
        k = 1-(t-TL['powerOn'])/.5; zoom += .014*k*k
    s = zoom*W_OUT/RW
    base = PIVOT*(W_OUT/RW)
    A = np.array([[s,0,base[0]-s*PIVOT[0]+hx],[0,s,base[1]-s*PIVOT[1]+hy+oy],[0,0,1.0]])
    Rm = np.vstack([cv2.getRotationMatrix2D((W_OUT/2,H_OUT/2), rot, 1.0), [0,0,1]])
    return Rm @ A, np.array([dx,dy,dz])

# ---------------------------------------------------------------- colour
def tonemap(x, exposure=1.05):
    x = x*exposure
    y = (x*(2.51*x+.03))/(x*(2.43*x+.59)+.14)
    return np.clip(y,0,1)**(1/2.2)

def hue_matrix(deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    k = np.full((3,3), 1/3)
    cross = np.array([[0,-1,1],[1,0,-1],[-1,1,0]])/math.sqrt(3)
    return (c*np.eye(3) + (1-c)*k + s*cross).astype(np.float32)

def screen_path(i): return f'{work}/screen/{i:04d}.jpg'
FRAMES = int(TL['dur']*TL['fps'])
_stats = None
def screen_stats():
    """mean linear colour of every UI frame, temporally smoothed: it lights the room"""
    s = []
    for i in range(FRAMES):
        im = cv2.imread(screen_path(i), cv2.IMREAD_REDUCED_COLOR_8).astype(np.float32)/255
        s.append((im**2.2).reshape(-1,3).mean(0))
    s = np.array(s); out = s.copy()
    for i in range(1, FRAMES):
        out[i] = out[i-1]*.55 + s[i]*.45
    return out

# ---------------------------------------------------------------- typography
def font(name, size): return ImageFont.truetype(f'/usr/share/fonts/opentype/inter/{name}.otf', size)
def tear(im, seed):
    """ragged edges, then the lettering is ripped into three strips pulled apart"""
    a = np.array(im); h, w = a.shape[:2]; r = np.random.default_rng(seed)
    nx, ny = (cv2.resize(r.standard_normal((h//6, w//6)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)*1.7 for _ in range(2))
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    a = cv2.remap(a, gx+nx, gy+ny, cv2.INTER_LINEAR)
    cuts = [np.interp(np.arange(w), np.linspace(0, w, w//14+2), y + r.uniform(-7, 7, w//14+2)) for y in (84, 112)]
    out = np.zeros_like(a)
    bands = [(-gy < 1, gy < cuts[0], -5, -3), (gy >= cuts[0], gy < cuts[1], 6, 0), (gy >= cuts[1], gy < h, -3, 4)]
    for lo, hi, dx, dy in bands:
        piece = np.where((lo & hi)[..., None], a, 0).astype(np.uint8)
        piece = cv2.warpAffine(piece, np.float32([[1,0,dx],[0,1,dy]]), (w, h))
        out = np.where(piece[..., 3:] > out[..., 3:], piece, out)
    return Image.fromarray(out)

def word_sprite(text):
    fnt = font('InterDisplay-SemiBold', 112)
    parts, x = [], 0
    for w in text.split(' '):
        width = int(fnt.getlength(w))
        im = Image.new('RGBA', (width+80, 220), (0,0,0,0))
        sh = Image.new('RGBA', im.size, (0,0,0,0))
        ImageDraw.Draw(sh).text((40,40), w, font=fnt, fill=(0,8,24,190))
        sh = sh.filter(ImageFilter.GaussianBlur(14))
        ImageDraw.Draw(sh).text((40,40), w, font=fnt, fill=(248,252,255,255))
        parts.append((x, tear(sh, len(parts)+len(text)))); x += width + int(fnt.getlength(' '))
    total = x - int(fnt.getlength(' '))
    if total > W_OUT-90:
        k = (W_OUT-90)/total
        parts = [(int(px*k), im.resize((int(im.width*k), int(im.height*k)), Image.LANCZOS)) for px,im in parts]
        total = int(total*k)
    return parts, total
WORDS = [(a['t'], a['word'], word_sprite(a['word'])) for a in TL['acts']]

def draw_words(img, t):
    canvas = None
    for i,(at, text, (parts,total)) in enumerate(WORDS):
        end = WORDS[i+1][0] if i+1 < len(WORDS) else TL['endCard']-.1
        if not (at <= t < end): continue
        canvas = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).convert('RGBA')
        out = ss((t-(end-.28))/.28)
        x0 = (W_OUT-total)//2
        for j,(px, spr) in enumerate(parts):
            p = ss((t-at-.05-j*.11)/.45); a = p*(1-out)
            if a <= 0.004: continue
            s = spr.copy()
            blur = (1-p)*12 + out*8
            if blur > .4: s = s.filter(ImageFilter.GaussianBlur(blur))
            s.putalpha(s.getchannel('A').point(lambda v: int(v*a)))
            canvas.alpha_composite(s, (x0+px-40, int(230 + (1-p)*48 - out*30)))
        # hairline accent under the headline
        g = ss((t-at-.3)/.5)*(1-out)
        if g > 0:
            d = ImageDraw.Draw(canvas)
            d.rounded_rectangle([W_OUT/2-52*g, 420, W_OUT/2+52*g, 426], 3, fill=(70,190,255,int(255*g)))
    if canvas is None: return img
    return cv2.cvtColor(np.asarray(canvas.convert('RGB')), cv2.COLOR_RGB2BGR)

yy, xx = np.mgrid[0:H_OUT, 0:W_OUT].astype(np.float32)
VIG = (1 - 0.34*np.clip((((xx-540)/760)**2 + ((yy-860)/1200)**2) - .12, 0, 1))[...,None]

def frame(i, stats):
    t = i/TL['fps']
    A, dolly = camera(t)
    on = ss((t-TL['powerOn'])/.35)
    scr = stats[i]
    lum = float(scr @ [0.07,0.72,0.21])
    # light levels
    a_amb = 0.66 + 0.56*on
    scr_col = (scr*0.62).astype(np.float32)
    mean = max(float(scr.max()), 1e-4)
    back_col = (np.array([1.0,0.42,0.16])*(1-on)*0.22 + on*(scr/mean*0.55 + np.array([0.45,0.18,0.08])))
    back_col = back_col.astype(np.float32)*(0.55 + 0.45*on)
    H = hue_matrix(t*38 % 360)[::-1, ::-1]      # hue rotation in BGR
    rgb_gain = 0.80 + 0.08*math.sin(t*2.4)

    def layer(L):
        Ht = (A @ plane_h(L, dolly)).astype(np.float64)
        rgbp = np.clip(cv2.transform(PASS[L,'rgb'], np.ascontiguousarray(H)), 0, None)
        col = PASS[L,'amb']*a_amb + PASS[L,'screen']*scr_col + rgbp*rgb_gain + PASS[L,'back']*back_col
        warp = lambda m, border: cv2.warpPerspective(m, Ht, (W_OUT,H_OUT), flags=cv2.INTER_LINEAR, borderMode=border)
        if L == 'wall':
            return warp(col, cv2.BORDER_REPLICATE), None, Ht
        return warp(col, cv2.BORDER_CONSTANT), warp(ALPHA[L], cv2.BORDER_CONSTANT)[...,None], Ht

    # source layers are 1.4x the output size, so warping never up-samples by more than ~1.2x
    acc, _, _ = layer('wall')
    for L in ('desk','mon'):
        col, a, Ht = layer(L)
        acc = col + acc*(1-a)
    img = tonemap(acc)

    # monitor content
    Hm = Ht
    q = cv2.perspectiveTransform(quad[None], Hm)[0]
    ui = cv2.imread(screen_path(i))
    wpx = int(np.linalg.norm(q[1]-q[0])*1.04); ui = cv2.resize(ui, (wpx, wpx*2//3), interpolation=cv2.INTER_AREA)
    h, w = ui.shape[:2]
    Hs = cv2.getPerspectiveTransform(np.float32([[0,0],[w,0],[w,h],[0,h]]), q.astype(np.float32))
    content = cv2.warpPerspective(ui, Hs, (W_OUT,H_OUT), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)/255
    mask = np.zeros((H_OUT,W_OUT), np.uint8)
    cv2.fillConvexPoly(mask, np.round(q*16).astype(np.int32), 255, cv2.LINE_AA, 4)
    mask = (mask.astype(np.float32)/255)[...,None]
    # glass: faint room reflection plus a soft diagonal sheen
    refl = tonemap(cv2.warpPerspective(PASS['mon','amb']*a_amb, Hm, (W_OUT,H_OUT)))*0.20
    u = (xx - q[:,0].min())/(q[:,0].max()-q[:,0].min()); v = (yy - q[:,1].min())/(q[:,1].max()-q[:,1].min())
    d = u*0.8 + v*0.6 - 0.34 - dolly[0]*2.2
    sheen = (np.exp(-(d/0.16)**2)*0.030 + np.exp(-((d-.36)/0.05)**2)*0.018)[...,None]
    shade = (1 - 0.05*np.clip(np.abs(u-.5)*2,0,1)**3)[...,None]
    shown = content*0.965*shade
    shown = 1 - (1-shown)*(1-np.clip(refl+sheen,0,1))
    img = img*(1-mask) + shown*mask

    # bloom from the panel
    small = cv2.resize(content*mask, (270,480), interpolation=cv2.INTER_AREA)
    glow = cv2.GaussianBlur(small,(0,0),7)*0.55 + cv2.GaussianBlur(small,(0,0),24)*0.45
    glow = cv2.resize(glow, (W_OUT,H_OUT), interpolation=cv2.INTER_LINEAR)
    img = 1 - (1-img)*(1-np.clip(glow*0.20*(1-mask*.9),0,1))

    # foreground plants
    col, a, _ = layer('plants')
    img = tonemap(col/np.maximum(a,1e-3))*a + img*(1-a)

    # LED bloom
    hi = cv2.resize(np.clip(img-0.72,0,1)*(1-mask), (270,480), interpolation=cv2.INTER_AREA)
    hi = cv2.resize(cv2.GaussianBlur(hi,(0,0),5), (W_OUT,H_OUT))
    img = img + hi*0.55

    img = img*VIG
    img = img + (img*img*(3-2*img) - img)*0.14
    fade = ss(t/0.6)*(1 - ss((t-(TL['dur']-.45))/.45))
    out = (np.clip(img*fade,0,1)*255).astype(np.float32)
    out = draw_words(out.astype(np.uint8), t).astype(np.float32)
    rng = np.random.default_rng(i)
    grain = cv2.resize(rng.standard_normal((960,540)).astype(np.float32), (W_OUT,H_OUT))
    out += (grain*1.7*fade)[...,None]
    return np.clip(out+0.5, 0, 255).astype(np.uint8)

_S = None
def job(i):
    cv2.imwrite(f'{work}/frames/{i:04d}.jpg', frame(i, _S), [cv2.IMWRITE_JPEG_QUALITY, 97])

if __name__ == '__main__':
    os.makedirs(f'{work}/frames', exist_ok=True)
    if '--times' in sys.argv:
        ts = [float(x) for x in sys.argv[sys.argv.index('--times')+1].split(',')]
        # stills only need the screen frames at those times
        S = np.zeros((FRAMES,3))
        for t in ts:
            i = int(t*TL['fps'])
            im = cv2.imread(screen_path(i), cv2.IMREAD_REDUCED_COLOR_8).astype(np.float32)/255
            S[i] = (im**2.2).reshape(-1,3).mean(0)
        for t in ts:
            cv2.imwrite(f'{work}/frames/t{t}.png', frame(int(t*TL['fps']), S))
    else:
        _S = screen_stats()
        with Pool(4) as p:
            for n,_ in enumerate(p.imap_unordered(job, range(FRAMES), chunksize=4)):
                if n % 100 == 0: print(n, flush=True)

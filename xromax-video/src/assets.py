"""Downloads the CC0 assets from Poly Haven and cuts the monitor wallpapers.  usage: assets.py <work_dir>"""
import json, os, sys, urllib.request
import numpy as np, cv2
W = sys.argv[1]; A = f'{W}/assets'
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'asset-fetch/1.0'}), timeout=600).read()
def save(u, p):
    if os.path.exists(p): return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    data = get(u)
    open(p, 'wb').write(data)
def files(n): return json.loads(get('https://api.polyhaven.com/files/'+n))

for n in ('potted_plant_02', 'potted_plant_04'):
    f = files(n)['blend']['2k']['blend']
    save(f['url'], f'{A}/models/{n}/{n}.blend')
    for rel, v in f.get('include', {}).items(): save(v['url'], f'{A}/models/{n}/{rel}')
for n, res in (('wood_table_001','4k'), ('plastered_wall_02','2k')):
    f = files(n)
    for k in ('Diffuse','nor_gl','Rough'): save(f[k][res]['jpg']['url'], f'{A}/tex/{n}/{k}.jpg')
save(files('kloofendal_48d_partly_cloudy_puresky')['hdri']['4k']['hdr']['url'], f'{A}/sky.hdr')

def wallpaper(name, u, pitch, fov, out, gain=1.04, sat=1.22, w=2160, h=1440):
    """flat view out of a 360 panorama; u = horizontal position in the panorama (0..1)"""
    pano = f'{A}/hdri/{name}.jpg'
    if not os.path.exists(pano): save(files(name)['tonemapped']['url'], pano)
    p = cv2.imread(pano); ph, pw = p.shape[:2]
    f = (w/2)/np.tan(np.radians(fov)/2)
    x, y = np.meshgrid(np.arange(w)-w/2+.5, np.arange(h)-h/2+.5)
    d = np.stack([x/f, -y/f, np.ones_like(x)], -1); d /= np.linalg.norm(d, axis=-1, keepdims=True)
    a = np.radians(pitch)
    dy = d[...,1]*np.cos(a) + d[...,2]*np.sin(a); dz = -d[...,1]*np.sin(a) + d[...,2]*np.cos(a)
    lon = np.arctan2(d[...,0], dz) + (u-.5)*2*np.pi; lat = np.arcsin(np.clip(dy,-1,1))
    mx = ((lon/(2*np.pi)+.5) % 1*pw).astype(np.float32); my = ((.5-lat/np.pi)*ph).astype(np.float32)
    img = cv2.remap(p, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_WRAP).astype(np.float32)/255
    l = img @ np.array([.114,.587,.299], np.float32)
    img = np.clip((l[...,None] + (img-l[...,None])*sat)*gain, 0, 1)
    img = img*.75 + img*img*(3-2*img)*.25
    img = np.clip(img + (img-cv2.GaussianBlur(img,(0,0),1.5))*.35, 0, 1)
    cv2.imwrite(out, (img*255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 93])

os.makedirs(f'{W}/wall', exist_ok=True)
for out, name, u, pitch, fov, gain in (
        ('alps','alps_field',.55,8,80,1.04), ('castle','champagne_castle_1',.27,7,80,1.04),
        ('lake','lakeside',.60,4,85,1.04), ('flowerroad','flower_road',.86,6,80,1.04),
        ('hills','hilly_terrain_01',.50,3,85,1.04),
        ('sky','kloofendal_48d_partly_cloudy_puresky',.3,18,90,1.04)):
    wallpaper(name, u, pitch, fov, f'{W}/wall/{out}.jpg', gain)

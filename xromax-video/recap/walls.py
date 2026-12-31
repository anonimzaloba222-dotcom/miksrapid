"""Vertical 9:16 wallpapers cut from Poly Haven panoramas.  usage: walls.py <pano_dir> <out_dir>"""
import sys, numpy as np, cv2
D, OUT = sys.argv[1:]
def cut(name, u, pitch, hfov, out, gain=1.03, sat=1.2, w=1296, h=2304):
    p = cv2.imread(f'{D}/{name}.jpg'); ph, pw = p.shape[:2]
    f = (w/2)/np.tan(np.radians(hfov)/2)
    x, y = np.meshgrid(np.arange(w)-w/2+.5, np.arange(h)-h/2+.5)
    d = np.stack([x/f, -y/f, np.ones_like(x)], -1); d /= np.linalg.norm(d, axis=-1, keepdims=True)
    a = np.radians(pitch)
    dy = d[...,1]*np.cos(a) + d[...,2]*np.sin(a); dz = -d[...,1]*np.sin(a) + d[...,2]*np.cos(a)
    lon = np.arctan2(d[...,0], dz) + (u-.5)*2*np.pi; lat = np.arcsin(np.clip(dy,-1,1))
    mx = ((lon/(2*np.pi)+.5) % 1*pw).astype(np.float32); my = ((.5-lat/np.pi)*ph).astype(np.float32)
    img = cv2.remap(p, mx, my, cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_WRAP).astype(np.float32)/255
    l = img @ np.array([.114,.587,.299], np.float32)
    img = np.clip((l[...,None] + (img-l[...,None])*sat)*gain, 0, 1)
    img = img*.72 + img*img*(3-2*img)*.28
    img = np.clip(img + (img-cv2.GaussianBlur(img,(0,0),1.3))*.3, 0, 1)
    cv2.imwrite(f'{OUT}/{out}.jpg', (img*255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 94])
cut('kloofendal_48d_partly_cloudy_puresky', .30, 16, 62, 'sky')
cut('alps_field', .54, 6, 58, 'alps')
cut('lakeside', .60, 3, 62, 'lake')
cut('champagne_castle_1', .27, 5, 60, 'castle')
cut('hilly_terrain_01', .57, 2, 60, 'hills')
cut('flower_road', .86, 8, 60, 'road')

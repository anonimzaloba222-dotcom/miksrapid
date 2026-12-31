"""Score for the recap: warm pads, soft pulse, glass chimes.  usage: sound.py <out.wav>"""
import sys, numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.io import wavfile
SR = 48000; DUR = 30.0; N = int(DUR*SR); BEAT = 0.6
CUTS = [3.6, 8.4, 13.2, 18.0, 22.8, 26.4]
rng = np.random.default_rng(26)
dry = np.zeros((N,2)); wet = np.zeros((N,2))
hz = lambda m: 440*2**((m-69)/12)
tt = lambda d: np.arange(int(d*SR))/SR
def filt(x, kind, f): return sosfilt(butter(2, f, kind, fs=SR, output='sos'), x, axis=0)
def env(n, a, r):
    e = np.ones(n); na, nr = int(a*SR), int(r*SR)
    e[:na] = np.sin(np.linspace(0, np.pi/2, na))**2; e[n-nr:] *= np.cos(np.linspace(0, np.pi/2, nr))**2
    return e
def add(x, at, gain=1.0, pan=0.0, send=0.0):
    i = int(at*SR)
    if i >= N: return
    if x.ndim == 1: x = np.stack([x*np.sqrt(1-pan), x*np.sqrt(1+pan)], 1)
    x = x[:N-i]*gain; dry[i:i+len(x)] += x; wet[i:i+len(x)] += x*send

def pad(notes, start, end, bright, gain):
    t = tt(end-start+1.0); o = np.zeros((len(t),2))
    for m in notes:
        for ch in (0,1):
            for det in (-.06,.02,.08):
                f = hz(m+det*(1 if ch else -1)); ph = rng.random()*6.28
                for h in range(1,7): o[:,ch] += np.sin(2*np.pi*f*h*t+ph*h)/h**1.7*min(1, bright/(f*h))**1.5
    add(o*env(len(t), .7, 1.2)[:,None]/(len(notes)*3), start, gain, send=.55)
# D major, rising through the story and resolving on the end card
CHORDS = [[50,57,61,66,69], [47,54,57,62,66], [43,50,57,59,66], [45,52,57,61,64], [47,54,59,62,69], [43,50,54,59,62], [50,57,62,66,69,73]]
for i,(a,b) in enumerate(zip([0]+CUTS, CUTS+[29.4])):
    pad(CHORDS[i], a, b, 1600+220*i, .34)

def kick():
    t = tt(.5); f = 46+65*np.exp(-t*30); return np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*9)
def noise(d, band, decay):
    t = tt(d); return filt(rng.standard_normal(len(t)), 'bandpass', band)*np.exp(-t*decay)
ROOT = [38,35,31,33,35,31,38]
for k in range(int(3.6/BEAT), int(26.4/BEAT)):
    at = k*BEAT; scene = sum(at >= c-1e-6 for c in CUTS)
    add(kick(), at, .30)
    add(noise(.07,[7000,12000],80), at+BEAT/2, .05, .25)
    add(noise(.05,[8000,13000],110), at+BEAT*.75, .022, -.3)
    if k % 2: add(noise(.2,[1500,5000],30), at, .07, 0, .6)
    t = tt(BEAT*.85); add(np.tanh(1.5*np.sin(2*np.pi*hz(ROOT[scene])*t))*env(len(t),.02,.2), at+.02, .085)

def bell(m, d=1.6):
    t = tt(d); f = hz(m)
    return sum(a*np.sin(2*np.pi*f*r*t)*np.exp(-t*k) for r,a,k in ((1,1,3.4),(2,.3,5),(3.01,.14,7),(4.2,.05,9)))*env(len(t),.004,.2)
# arpeggio
j = 0; at = 3.6
while at < 26.4:
    scene = sum(at >= c-1e-6 for c in CUTS)
    ch = CHORDS[scene]; add(bell(ch[(j*2) % len(ch)]+12, .7), at, .030, .55*(-1)**j, .9); at += BEAT/2; j += 1
# element reveals
def sparkle(start, notes, step, g=.045):
    for i,m in enumerate(notes): add(bell(m), start+i*step, g, -.5+i/max(1,len(notes)-1), .85)
for i in range(14): add(noise(.03,[2500,6000],240), 3.95+1.9*(1-(1-i/13)**.45), .10, 0, .2)    # counter ticks
sparkle(8.4+.55, [74,78,81,83,86], .16)
sparkle(13.2+.8, [69,73,74,78,81,85,86], .055, .025)
sparkle(13.2+1.8, [86,90], .08)
sparkle(18+1.05, [74,81,86,90], .09)
sparkle(22.8+.3, [78,81,85,90], .12)
sparkle(26.4+.45, [74,78,81,86,90], .09, .07)
sparkle(26.4+1.35, [86,93], .07)

def sweep(d, f0, f1, shape):
    t = tt(d); x = rng.standard_normal(len(t)); o = np.zeros(len(t)); n = 1024
    for i in range(0, len(t), n):
        fc = f0*(f1/f0)**(i/len(t)); seg = filt(x[max(0,i-n):i+n], 'bandpass', [fc*.6, fc*1.6])
        o[i:i+n] = seg[-len(o[i:i+n]):]
    return o*shape(t/d)
def boom():
    t = tt(2.2); f = 36+55*np.exp(-t*9); return np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*2)*env(len(t),.004,.4)
for i,c in enumerate(CUTS):
    add(sweep(.9, 250, 4500, lambda p: np.sin(np.pi*p)**2.4), c-.45, .11, (-1)**i*.35, .6)
for c in (3.6, 26.4):
    add(sweep(1.4, 200, 7500, lambda p: p**3), c-1.35, .10, 0, .5); add(boom(), c, .48, 0, .15)
add(boom(), .12, .4, 0, .2); sparkle(.55, [74,81,85,90], .1, .06)

t = tt(2.6); ir = rng.standard_normal((len(t),2))*np.exp(-t*2.6)[:,None]
ir = filt(filt(ir,'lowpass',6500),'highpass',250); ir /= np.sqrt((ir**2).sum(0))
rev = np.stack([fftconvolve(wet[:,c], ir[:,c])[:N] for c in (0,1)], 1)
mix = np.tanh(filt(dry+rev*.55,'highpass',28)*1.2)/1.2*env(N,.08,.9)[:,None]
wavfile.write(sys.argv[1], SR, (mix/np.abs(mix).max()*.89*32767).astype(np.int16))

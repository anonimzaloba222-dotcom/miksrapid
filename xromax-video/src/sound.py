"""Original score and sound design, synthesised from the shared timeline.  usage: sound.py <out.wav>"""
import sys, os, numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.io import wavfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from timeline import TL

SR = 48000; N = int(TL['dur']*SR)
rng = np.random.default_rng(5)
dry = np.zeros((N,2)); wet = np.zeros((N,2))     # wet = reverb send

def add(sig, at, gain=1.0, pan=0.0, send=0.0):
    i = int(at*SR)
    if i >= N: return
    if sig.ndim == 1:
        sig = np.stack([sig*np.sqrt((1-pan)/2), sig*np.sqrt((1+pan)/2)], 1)*1.414
    sig = sig[:N-i]*gain
    dry[i:i+len(sig)] += sig
    if send: wet[i:i+len(sig)] += sig*send

def tt(d): return np.arange(int(d*SR))/SR
def filt(x, kind, f, order=2): return sosfilt(butter(order, f, kind, fs=SR, output='sos'), x, axis=0)
def env(n, a, r):
    e = np.ones(n); na, nr = int(a*SR), int(r*SR)
    e[:na] = np.sin(np.linspace(0, np.pi/2, na))**2
    e[n-nr:] *= np.cos(np.linspace(0, np.pi/2, nr))**2
    return e
hz = lambda m: 440*2**((m-69)/12)

# ---- warm pad
def pad(notes, start, end, bright, gain):
    d = end-start+1.2; t = tt(d); out = np.zeros((len(t),2))
    for m in notes:
        for ch in (0,1):
            for det in (-0.07, 0.03, 0.09):
                f = hz(m + det*(1 if ch else -1))
                ph = rng.random()*6.28
                for h in range(1,7):
                    out[:,ch] += np.sin(2*np.pi*f*h*t+ph*h)/h**1.7 * min(1, bright/(f*h))**1.5
    out *= env(len(t), 0.9, 1.4)[:,None] / (len(notes)*3)
    add(out, start, gain, send=0.5)

D9, Bm9, G9, A11, Dhi = [50,57,61,64,66], [47,54,57,61,62], [43,50,54,57,59], [45,52,55,59,62], [50,57,62,66,69,73]
pad([38,50,57], 0.0, 4.5, 500, 0.20)
pad(D9, 4.55, 9.6, 2600, 0.34); pad(Bm9, 9.6, 15.2, 2000, 0.30)
pad(G9, 15.2, 18.0, 2400, 0.28); pad(A11, 18.0, 20.8, 2600, 0.28); pad(Bm9, 20.8, 23.7, 3000, 0.30)
pad(Dhi, 23.7, 29.4, 3400, 0.40)

# ---- soft rhythm: 4 beats per interaction scene
BEAT = 0.7
def kick():
    t = tt(0.5); f = 46 + 70*np.exp(-t*30)
    return np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*9)
def hat(): t = tt(0.08); return filt(rng.standard_normal(len(t)), 'highpass', 7500)*np.exp(-t*70)
def snap():
    t = tt(0.18); return filt(rng.standard_normal(len(t)), 'bandpass', [1400,5200])*np.exp(-t*34)
k = 0
while (at := 9.6 + k*BEAT) < TL['endCard']-0.2:
    full = at >= 15.1
    if full or k % 2 == 0: add(kick(), at, 0.34 if full else 0.22)
    add(hat(), at+BEAT/2, 0.05 if full else 0.028, 0.25)
    if full:
        add(hat(), at+BEAT*.25, 0.018, -0.3); add(hat(), at+BEAT*.75, 0.022, -0.2)
        if k % 2 == 1: add(snap(), at, 0.085, send=0.6)
    root = [35,35,31,33,35][min(4, 0 if at < 15.1 else 2 + int((at-15.2)//2.8))]
    t = tt(BEAT*.9)
    add(np.tanh(1.6*np.sin(2*np.pi*hz(root)*t))*env(len(t),0.02,0.25), at, 0.10 if full else 0.07)
    k += 1

# ---- plucked arpeggio
def pluck(m, d=0.6):
    t = tt(d); f = hz(m)
    return (np.sin(2*np.pi*f*t + 1.4*np.exp(-t*18)*np.sin(2*np.pi*f*2*t)))*np.exp(-t*8)*env(len(t),0.003,0.05)
for seq, start, end in (([62,69,73,78], 5.6, 9.4), ([67,71,74,78], 15.2, 18.0), ([69,74,76,81], 18.0, 20.8), ([71,73,78,81], 20.8, 23.6)):
    j = 0; step = BEAT/2 if start >= 15 else BEAT
    while start + j*step < end:
        add(pluck(seq[j % 4] + (12 if j % 8 == 7 else 0)), start+j*step, 0.055, 0.5*(-1)**j, send=0.9); j += 1

# ---- keyboard and mouse
def keyclick(space=False):
    t = tt(0.09)
    tick = filt(rng.standard_normal(len(t)), 'bandpass', [1800+rng.random()*900, 6500])*np.exp(-t*190)
    thock = np.sin(2*np.pi*(150 if space else 230+rng.random()*80)*t)*np.exp(-t*75)
    up = np.zeros(len(t)); n = int(.055*SR)
    up[n:] = tick[:len(t)-n]*0.25
    return tick*0.8 + thock*(0.9 if space else 0.55) + up
typed = [TL['intro'], TL['whatif'], TL['meet']] + [a['prompt'] for a in TL['acts']]
for o in typed:
    for ch, at in zip(o['text'], o['keys']):
        add(keyclick(ch == ' '), at, 0.17*(0.8+rng.random()*0.4), rng.uniform(-.25,.25), send=0.12)
def mclick():
    t = tt(0.05); return filt(rng.standard_normal(len(t)), 'bandpass', [2500,7000])*np.exp(-t*260) + np.sin(2*np.pi*900*t)*np.exp(-t*160)*.4
for at in [10.17, TL['send1']] + [a['send'] for a in TL['acts']]:
    add(mclick(), at, 0.30, 0.3)

# ---- interface chimes
def bell(m, d=1.8):
    t = tt(d); f = hz(m)
    return sum(a*np.sin(2*np.pi*f*r*t)*np.exp(-t*k) for r,a,k in ((1,1,3.2),(2.0,.35,5),(3.01,.18,7),(4.2,.07,9)))*env(len(t),0.004,0.2)
for at in [TL['reply1']] + [a['send']+.3 for a in TL['acts']]:
    add(bell(81), at, 0.07, -0.2, send=0.8); add(bell(88), at+0.09, 0.055, 0.2, send=0.8)
for j in range(4): add(bell([74,78,81,85][j], 0.8), 22.47+j*0.22, 0.04, -0.5+j*0.33, send=0.7)
for j in range(5): add(bell([78,81,83,85,90][j], 0.6), 19.67+j*0.1, 0.03, -0.5+j*0.25, send=0.7)

# ---- transitions
def sweep(d, f0, f1, shape):
    t = tt(d); x = rng.standard_normal(len(t)); out = np.zeros(len(t)); n = 1024
    for i in range(0, len(t), n):
        fc = f0*(f1/f0)**(i/len(t))
        out[i:i+n] = filt(x[max(0,i-n):i+n], 'bandpass', [fc*0.6, fc*1.6])[-len(out[i:i+n]):]
    return out*shape(t/d)
whoosh = lambda: sweep(0.75, 300, 5000, lambda p: np.sin(np.pi*p)**2.5)
for at in (7.5, 9.5, 15.15, 17.95, 20.75):
    add(whoosh(), at-0.30, 0.10, rng.uniform(-.4,.4), send=0.6)
add(sweep(1.2, 200, 7000, lambda p: p**3), TL['powerOn']-1.2, 0.11, send=0.5)
add(sweep(1.5, 200, 8000, lambda p: p**3), TL['endCard']-1.45, 0.13, send=0.5)

def boom(d=2.4):
    t = tt(d); f = 36 + 55*np.exp(-t*9)
    return np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*1.9)*env(len(t),0.004,0.4)
for at, g in ((TL['powerOn'], 0.50), (TL['endCard'], 0.55)):
    add(boom(), at, g, send=0.15)
    add(sweep(1.6, 9000, 2500, lambda p: np.exp(-p*4)), at, 0.07, send=1.0)
    for j,m in enumerate((74,81,86)): add(bell(m, 2.6), at+0.02+j*0.05, 0.06, -0.4+j*0.4, send=1.0)
for j,m in enumerate((74,78,81,86,90)):               # logo resolves
    add(bell(m, 3.2), TL['endCard']+1.15+j*0.09, 0.07, -0.6+j*0.3, send=1.0)
add(bell(93, 2.5), TL['endCard']+2.15, 0.035, 0.0, send=1.0)

# ---- room reverb and master
t = tt(2.6)
ir = rng.standard_normal((len(t),2))*np.exp(-t*2.6)[:,None]
ir = filt(filt(ir, 'lowpass', 6500), 'highpass', 250)
ir /= np.sqrt((ir**2).sum(0))
rev = np.stack([fftconvolve(wet[:,c], ir[:,c])[:N] for c in (0,1)], 1)
mix = filt(dry + rev*0.55, 'highpass', 28)
mix = np.tanh(mix*1.25)/1.25
mix *= env(N, 0.15, 0.9)[:,None]
mix /= np.abs(mix).max()/0.89
wavfile.write(sys.argv[1], SR, (mix*32767).astype(np.int16))

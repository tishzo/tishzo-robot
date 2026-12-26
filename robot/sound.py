"""Original, fully synthesised soundtrack for @tishzo reels. No samples, no downloads.

  python sound.py cues.json --out demo                       -> demo.wav, demo.m4a
  python sound.py cues.json --video take.mp4 --out final     -> also final.mp4, model sound REPLACED
  python sound.py cues.json --video take.mp4 --mix -8 --out final   -> model sound kept, 8 LU below ours
  --no-music drops music_a / music_b / plink;  --spec saves a spectrogram PNG;  --list names the sounds

cues.json: {"length": 12, "mute_video": [[4.5, 5.6]], "cues": [
   {"sound": "thump", "start": 5.0, "length": 0.7, "gain": 0, "pan": -0.4}, ...]}
start/length in seconds, gain in dB (0 = normal level for that sound), pan -1..1 optional.
snore, shuffle and tail repeat to fill their length ("period" = seconds per breath / scoot / wag, optional).
With --video the video's own length is used instead of "length".
mute_video = parts of the model's own sound to silence in --mix mode (stops double thumps).
"""
import argparse, json, re, subprocess, sys, zlib
import numpy as np
from scipy.signal import butter, sosfiltfilt, sosfilt, fftconvolve
import imageio_ffmpeg

SR = 48000
FF = imageio_ffmpeg.get_ffmpeg_exe()
TARGET, TP_MAX = -14.0, -1.5

# ---------- small tools
def n_(sec): return max(1, int(round(sec * SR)))
def t_(sec): return np.arange(n_(sec)) / SR
def db(x): return 10 ** (x / 20)
def filt(x, lo=None, hi=None, order=2):
    if lo and hi: s = butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    elif lo: s = butter(order, lo, "highpass", fs=SR, output="sos")
    else: s = butter(order, hi, "lowpass", fs=SR, output="sos")
    return sosfilt(s, x)
def fade(x, a=.01, r=.03):
    a, r = min(n_(a), len(x) // 2), min(n_(r), len(x) // 2)
    x = x.copy()
    x[:a] *= .5 - .5 * np.cos(np.pi * np.arange(a) / a)
    x[-r:] *= .5 + .5 * np.cos(np.pi * np.arange(1, r + 1) / r)
    return x
def curve(sec, pts):
    """smooth envelope through (fraction, value) points"""
    p = np.array(pts, float); x = np.linspace(0, 1, n_(sec))
    y = np.interp(x, p[:, 0], p[:, 1]); k = max(3, n_(min(.03, sec / 12)))
    w = np.hanning(k + 2)[1:-1]; w /= w.sum()
    return np.convolve(np.pad(y, (k, k), mode="edge"), w, "same")[k:-k]
def slow(rng, sec, hz):
    """slow random movement, 0..1"""
    m = int(sec * hz) + 4
    return np.interp(np.arange(n_(sec)) / SR * hz, np.arange(m), rng.random(m))
def put(buf, x, at):
    i = int(round(at * SR)); j = max(0, -i); i = max(0, i)
    m = min(len(x) - j, len(buf) - i)
    if m > 0: buf[i:i + m] += x[j:j + m]
def glide(f): return np.sin(2 * np.pi * np.cumsum(f) / SR)

# ---------- sounds: each returns mono at any level; level() sets the normal loudness
def one_snore(rng, period):
    out = np.zeros(n_(period))
    # breath in: soft fluttery rattle with small-animal formants
    a = period * .40; f0 = 44 * (1 + .12 * slow(rng, a, 6)) * curve(a, [(0, .8), (.6, 1.1), (1, 1.0)])
    ph = np.cumsum(f0) / SR % 1
    src = rng.standard_normal(n_(a)) * (.25 + np.exp(-ph * 4.0) * np.minimum(ph / .06, 1))
    x = filt(src, 480, 820) + .8 * filt(src, 1250, 1800) + .3 * filt(src, 2600, 3600)
    x *= curve(a, [(0, 0), (.25, .45), (.7, 1), (.9, .5), (1, 0)])
    put(out, fade(x, .03, .05), .02)
    # breath out: airy "pfff" with a faint falling whistle
    b = period * .36
    y = filt(rng.standard_normal(n_(b)), 700, 2600, 1) * curve(b, [(0, 0), (.12, .55), (.4, .4), (1, 0)]) * .32
    f = curve(b, [(0, 980), (.2, 1080), (1, 720)]) * (1 + .012 * np.sin(2 * np.pi * 6 * t_(b)))
    y += glide(f) * curve(b, [(0, 0), (.2, .16), (.55, .10), (1, 0)])
    put(out, fade(y, .03, .06), period * .52)
    return out

def snore(rng, L, c):
    p = min(c.get("period", 2.4), L); out = np.zeros(n_(L)); k = max(1, round(L / p)); p = L / k
    for i in range(k): put(out, one_snore(rng, p) * rng.uniform(.88, 1.0), i * p)
    return out

def slide(rng, L, c):
    x = rng.standard_normal(n_(L)); m = slow(rng, L, 7); lo = filt(x, 350, 1100, 1); hi = filt(x, 1500, 5200, 1)
    y = lo * .9 + hi * (.25 + .6 * m)
    grain = np.maximum(filt(np.abs(rng.standard_normal(n_(L))) - .8, None, 90), 0)          # cloth texture
    y *= .5 + .5 * slow(rng, L, 4) + 2.0 * grain
    return y * curve(L, [(0, 0), (.15, .6), (.55, 1), (.85, .8), (1, 0)])

def shuffle(rng, L, c):
    """belly scoots: short sheet strokes with a tiny pause between"""
    p = c.get("period", .62); k = max(1, round(L / p)); p = L / k; out = np.zeros(n_(L))
    for i in range(k):
        d = p * .66; put(out, slide(rng, d, c) / 1.0 * rng.uniform(.8, 1), i * p)
        put(out, thump(rng, .3, c, f=1.5, puff=.5) * .06, i * p + d * .8)                      # soft weight landing
    return out

def effort(rng, L, c):
    """tiny closed-mouth 'hnf' of effort through the nose"""
    z = rng.standard_normal(n_(L)); e = curve(L, [(0, 0), (.12, 1), (.4, .55), (1, 0)])
    f = curve(L, [(0, 215), (.2, 265), (1, 190)]); hum = sum(a * glide(k * f) for k, a in [(1, 1), (2, .7), (3, .45), (4, .2)])
    return fade((.9 * filt(z, 800, 2100) + .22 * hum) * e, .015, .04)

def drop(rng, L, c):
    x = rng.standard_normal(n_(L)); w = np.linspace(0, 1, n_(L))
    y = filt(x, 900, 3200, 1) * (1 - w) + filt(x, 300, 1100, 1) * w * 1.6
    return y * curve(L, [(0, 0), (.6, 1), (.85, .5), (1, 0)])

def thump(rng, L, c, f=1.0, puff=1.0):
    L = max(L, .3); t = t_(L); at = np.minimum(t / .006, 1)
    body = np.tanh(2.2 * glide(f * (88 + 105 * np.exp(-t / .045))) * np.exp(-t / .13))       # tanh adds overtones small speakers can play
    mid = glide(f * (235 + 150 * np.exp(-t / .03))) * np.exp(-t / .075)
    air = filt(rng.standard_normal(len(t)), 260, 1300, 1) * np.exp(-t / .07)
    settle = filt(rng.standard_normal(len(t)), 700, 2600, 1) * np.exp(-((t - .17) / .07) ** 2)
    return fade(filt((.55 * body + .75 * mid + puff * air + .16 * puff * settle) * at, 55, 4200, 1), .002, .08)

def flump(rng, L, c):
    """the main joke: heavy fluffy body lands on a rug, with one small bounce"""
    def hit(d, f, dec):
        t = t_(d); z = rng.standard_normal(len(t))
        x = .7 * glide(f * (125 + 130 * np.exp(-t / .04))) + 1.0 * glide(f * (330 + 170 * np.exp(-t / .035))) + .8 * glide(f * (540 + 120 * np.exp(-t / .03)))
        x = x + 1.6 * filt(z, 320, 1100, 1) / .25 * .3
        x = np.tanh(1.5 * x * np.minimum(t / .006, 1)) * np.exp(-np.maximum(t - dec * .5, 0) / dec)     # dense: loud without a high peak
        x = np.tanh(1.3 * filt(x, 90, 2400, 1)) + .08 * filt(z, 900, 3000, 1) * np.exp(-((t - .2) / .08) ** 2)
        return fade(x, .002, .1)
    out = np.zeros(n_(max(L, .65))); put(out, hit(.5, 1, .10), 0); put(out, hit(.35, 1.25, .05) * .3, .19); return out

def paw(rng, L, c): return thump(rng, L, c, f=1.45, puff=.8)

def sigh(rng, L, c):
    a, b = .26 * L, .70 * L; out = np.zeros(n_(L))
    put(out, fade(filt(rng.standard_normal(n_(a)), 1500, 4200, 1) * curve(a, [(0, 0), (.6, .45), (1, 0)])), 0)
    z = rng.standard_normal(n_(b)); w = np.linspace(0, 1, n_(b))
    y = filt(z, 1100, 2300) * (1 - w) + filt(z, 600, 1300) * w + .25 * filt(z, 2800, 4800, 1) * (1 - w)
    f = curve(b, [(0, 330), (.2, 350), (1, 215)]); hum = (glide(f) + .55 * glide(2 * f) + .3 * glide(3 * f)) * .20
    put(out, fade((y + hum) * curve(b, [(0, 0), (.1, 1), (.35, .7), (1, 0)])), .29 * L)
    return out

def tail(rng, L, c):
    out = np.zeros(n_(L)); p = c.get("period", .27); t = 0.; i = 0
    while t < L - .16:
        g = min(1, .45 + .14 * i) * rng.uniform(.88, 1)
        put(out, thump(rng, .3, c, f=1.75 * (1.06 if i % 2 else 1), puff=.55) * g, t)
        put(out, filt(rng.standard_normal(n_(p * .8)), 1200, 4200, 1) * np.hanning(n_(p * .8)) * .10 * g, t + p * .2)
        t += p * (1.25 if i < 2 else 1) * rng.uniform(.97, 1.03); i += 1
    return fade(out, .002, .06)

def room(rng, L, c):
    m = n_(L) + SR; X = np.fft.rfft(rng.standard_normal(m)); f = np.fft.rfftfreq(m, 1 / SR)
    X *= 1 / np.sqrt(np.maximum(f, 80)) * (f > 60)
    y = filt(np.fft.irfft(X, m), 120, 3500, 1)[SR // 2:SR // 2 + n_(L)]
    return fade(y * (.9 + .2 * slow(rng, L, .8)), .02, .02)

# ---------- music: made-up notes, two simple instruments
def hz(m): return 440 * 2 ** ((m - 69) / 12)
def pizz(m, g=1., d=.55):
    t = t_(d); f = hz(m)
    y = sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * (6.5 + 4.5 * k)) for k, a in enumerate([1, .62, .38, .2, .1], 1))
    return fade(y * np.minimum(t / .003, 1) * g, .001, .1)
def bell(m, g=1., d=1.6):
    t = t_(d); f = hz(m)
    y = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * q) for r, a, q in [(1, 1, 2.6), (2, .35, 4), (3.01, .16, 7), (5.4, .06, 14)])
    return fade(y * np.minimum(t / .004, 1) * g, .001, .25)
def seq(L, notes, beat):
    out = np.zeros(n_(L))
    for b, ins, m, g in notes:
        if b * beat < L - .02: put(out, ins(m, g), b * beat)
    return out
def music_a(rng, L, c):
    """tiptoe pizzicato; the last bar walks down and stops on an unfinished note"""
    bars = max(1, round(L / 2.3)); beat = L / (bars * 4); N = []
    tune = [[(0, 74), (.75, 78), (1.5, 76), (2.5, 81), (3, 79)], [(0, 78), (.75, 74), (1.5, 71), (2, 73), (3, 76)]]
    bass = [(50, 57), (55, 57)]
    for b in range(bars):
        o = 4 * b; N += [(o, pizz, bass[b % 2][0] + 12, .75), (o + 2, pizz, bass[b % 2][1] + 5, .6)]
        if b == bars - 1: N += [(o + i * .5, pizz, m, .8 + .04 * i) for i, m in enumerate([81, 79, 78, 76, 75, 73, 70])]
        else: N += [(o + x, pizz, m, .85) for x, m in tune[b % 2]]
    return fade(seq(L, N, beat), .001, .05)
def music_b(rng, L, c):
    """warm music-box answer that resolves"""
    beats = max(4, round(L / .62)); beat = L / beats; e = beats - 1
    N = [(x, bell, m, .8) for x, m in [(0, 74), (.5, 78), (1, 81), (1.5, 83), (2, 81), (2.5, 78)] if x < e]
    N += [(0, pizz, 55, .6), (0, bell, 71, .3), (1, pizz, 59, .5), (2, pizz, 57, .6), (2, bell, 73, .3)]
    N += [(x, bell, m, .5) for x, m in [(3, 79), (3.5, 76), (4, 78), (4.5, 81)] if x < e - .3]
    N += [(e, bell, 86, .8), (e, bell, 78, .45), (e, bell, 74, .45), (e, pizz, 50, .8), (e, pizz, 62, .6)]
    return seq(L, N, beat)
def plink(rng, L, c):
    out = np.zeros(n_(max(L, .5))); put(out, pizz(70), 0); put(out, pizz(69, .8), .16); return out

# name: (function, normal level dBFS in the band phones can play, pan, reverb)
SOUNDS = {"room": (room, -47, 0, 0), "snore": (snore, -25.5, .25, .10), "slide": (slide, -23, -.05, .08),
          "shuffle": (shuffle, -22, -.3, .08), "effort": (effort, -21.5, -.25, .08), "drop": (drop, -25, -.2, .08),
          "thump": (flump, -7.5, -.12, .16), "paw": (paw, -22.5, .1, .10), "sigh": (sigh, -19.5, -.15, .08),
          "tail": (tail, -19.5, -.3, .10), "music_a": (music_a, -21, 0, .16), "music_b": (music_b, -23, 0, .22),
          "plink": (plink, -21.5, 0, .16)}
MUSIC = {"music_a", "music_b", "plink"}

def level(x, target):
    """set the loudest 100 ms above 200 Hz to target, so 0 dB means the same at any length"""
    h = np.pad(filt(x, 200), n_(.05)); e = fftconvolve(h * h, np.ones(n_(.1)) / n_(.1), "same")
    return x * db(target) / max(np.sqrt(e.max()), 1e-9)
def reverb(x, amt):
    r = np.random.default_rng(7); t = t_(.35); o = []; x = np.pad(x, (0, len(t)))
    for _ in range(2):
        ir = filt(r.standard_normal(len(t)), 250, 5000, 1) * np.exp(-t / .07) * np.minimum(t / .008, 1)
        o.append(fftconvolve(x, ir / np.sqrt((ir ** 2).sum()))[:len(x)] * amt)
    return np.stack(o, 1)

def build(cues, total, music=True):
    mix = np.zeros((n_(total), 2)); seen = {}
    for c in cues:
        name = c["sound"]
        if name not in SOUNDS: sys.exit(f"unknown sound '{name}'. Known: {', '.join(SOUNDS)}")
        if name in MUSIC and not music: continue
        fn, tgt, pan, rv = SOUNDS[name]; k = seen[name] = seen.get(name, 0) + 1
        L = total - c["start"] if name == "room" else float(c.get("length", 1))              # room always runs to the end
        x = fn(np.random.default_rng(zlib.crc32(f"{name}{k}".encode())), L, c)                # same sound every run
        x = level(x, tgt) * db(c.get("gain", 0)); p = (c.get("pan", pan) + 1) * np.pi / 4
        put(mix, np.stack([x * np.cos(p), x * np.sin(p)], 1) * 2 ** .5, c["start"])
        if rv: put(mix, reverb(x, rv), c["start"])
    return mix

# ---------- ffmpeg in/out, loudness
def ff(args, data=None): return subprocess.run([FF, "-hide_banner", "-y"] + args, input=data, capture_output=True)
def load(path):
    r = ff(["-i", path, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"])
    return np.frombuffer(r.stdout, "<f4").reshape(-1, 2).astype(float) if len(r.stdout) >= 8 else None
def duration(path):
    m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", ff(["-i", path]).stderr)
    if not m: sys.exit(f"cannot read {path}")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
def raw(x): return x.astype("<f4").tobytes()
RAW = ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]
def meas(x=None, path=None):
    r = ff((RAW if path is None else ["-i", path]) + ["-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], None if path else raw(x))
    e = r.stderr.decode("utf8", "replace")[-900:]
    I = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", e); P = re.search(r"Peak:\s+(-?[\d.]+|-inf)", e)
    return (float(I[1]), float(P[1])) if I and P else (-70., -99.)
def master(x, out):
    """norm.py method: measure, gain, limiter, re-measure; judged on the encoded file"""
    lim, g = -2.5, TARGET - meas(x)[0]
    for _ in range(8):
        ch = f"volume={g:.2f}dB,aresample=192000,alimiter=limit={lim:.2f}dB:attack=1:release=50:level=false:latency=true,aresample={SR}"
        r = ff(RAW + ["-af", ch, "-c:a", "pcm_s24le", out + ".wav"], raw(x))
        if r.returncode: sys.exit(r.stderr.decode("utf8", "replace")[-600:])
        ff(["-i", out + ".wav", "-c:a", "aac", "-b:a", "256k", out + ".m4a"])
        i, p = meas(path=out + ".m4a"); print(f"  gain {g:+.2f} dB, limit {lim:.2f} -> {i:.1f} LUFS, true peak {p:.1f} dB")
        if abs(i - TARGET) <= .3 and p <= TP_MAX: return i, p, True
        g += TARGET - i
        if p > TP_MAX: lim -= p - TP_MAX + .2
    return i, p, abs(i - TARGET) <= .5 and p <= TP_MAX

# ---------- checks by measurement
def clicks(x):
    """times where the waveform jumps far more than its surroundings (a digital click)"""
    d = np.abs(np.diff(x.mean(1), 3)); k = n_(.01)
    loc = np.sqrt(np.maximum(fftconvolve(d * d, np.ones(k) / k, "same"), 0)) + 2e-4
    return sorted({round(float(h) / SR, 2) for h in np.flatnonzero(d > 9 * loc)})
def rms_db(x, win=.05):
    k = n_(win); m = len(x) // k; return 20 * np.log10(np.sqrt((x[:m * k].reshape(m, k, -1) ** 2).mean((1, 2))) + 1e-9)
def longest(mask, win=.05):
    best = run = 0
    for v in mask: run = run + 1 if v else 0; best = max(best, run)
    return best * win
def report(path, cues, music):
    x = load(path); hp = butter(4, 300, "highpass", fs=SR, output="sos"); ph = sosfiltfilt(hp, x, axis=0)
    X = (np.abs(np.fft.rfft(x, axis=0)) ** 2).sum(1); f = np.fft.rfftfreq(len(x), 1 / SR); r, rp = rms_db(x), rms_db(ph)
    print(f"checks on {path}  ({len(x) / SR:.2f} s)")
    print(f"  largest sample {np.abs(x).max():.3f} (1.0 = clipping); clicks found: {clicks(x) or 'none'}")
    print(f"  longest stretch under -50 dBFS: {longest(r < -50):.2f} s; under -40 dBFS: {longest(r < -40):.2f} s")
    print(f"  energy above 200 Hz: {100 * X[f > 200].sum() / X.sum():.0f}%; above 300 Hz: {100 * X[f > 300].sum() / X.sum():.0f}%")
    print(f"  only above 300 Hz (small speaker): {meas(ph)[0]:.1f} LUFS; as mono: {meas(np.repeat(x.mean(1)[:, None], 2, 1))[0]:.1f} LUFS")
    for c in cues:
        if c["sound"] == "room" or (c["sound"] in MUSIC and not music): continue
        a, b = int(c["start"] / .05), int((c["start"] + c.get("length", 1)) / .05) + 1; q = rp[max(0, a - 8):a]
        if len(rp[a:b]): print(f"    {c['start']:5.2f}s {c['sound']:8} loudest above 300 Hz {rp[a:b].max():6.1f} dBFS" + (f"; 0.4 s before it {10 * np.log10((10 ** (q / 10)).mean()):6.1f}" if len(q) else ""))

# ---------- the daily reel: the clip's own sounds + soft music + a puppy snore ----------
def number(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _bp(x, lo, hi): return sosfilt(butter(2, [lo, hi], "bandpass", fs=SR, output="sos"), x)


def _swell(n, a, r):
    e, a, r = np.ones(n), min(n_(a), n // 2), min(n_(r), n // 2)
    e[:a] = .5 - .5 * np.cos(np.pi * np.arange(a) / a)
    e[-r:] *= .5 + .5 * np.cos(np.pi * np.arange(r) / r)
    return e


def _inhale(sec, rng, r=.12):
    t = t_(sec)
    f = np.interp(t, [0, sec * .6, sec], [27, 34, 31]) * (1 + .05 * np.interp(t, np.linspace(0, sec, 8), rng.normal(size=8)))
    ph = np.cumsum(f) / SR
    k = np.floor(ph).astype(int)
    pulse = np.exp(-(ph % 1) * 5.5) * (.8 + .4 * rng.random(k.max() + 2))[k]
    src = pulse * (rng.normal(size=len(t)) * .5 + np.sin(2 * np.pi * np.cumsum(f * 5) / SR) * .9)
    y = .6 * _bp(src, 230, 420) + .85 * _bp(src, 620, 980) + .22 * _bp(src, 1500, 2100)
    return y / np.abs(y).max() * _swell(len(t), .2, r)


def _exhale(sec, rng):
    t = t_(sec)
    air = _bp(rng.normal(size=len(t)), 500, 1700)
    whistle = np.sin(2 * np.pi * np.cumsum(np.interp(t, [0, sec], [980, 690]) * (1 + .006 * np.sin(2 * np.pi * 6 * t))) / SR)
    return (.22 * air / np.abs(air).max() + .20 * whistle) * _swell(len(t), .10, .28)


def puppy_snore(total, start, stop):
    """Soft snores from start to stop. The last one is cut off suddenly: that is when the sleeper wakes up."""
    rng, out, at = np.random.default_rng(7), np.zeros(n_(total)), start + .12
    while at < stop - .3:
        breath = min(.85, stop - at)
        put(out, (1 if breath == .85 else .4) * _inhale(breath, rng, .12 if breath == .85 else .02), at)
        if at + .96 + .58 < stop:
            put(out, _exhale(.58, rng), at + .96)
        at += 1.8
    return out


def _loud(x):
    """How loud the busy fifth of a sound is, so different sounds can be balanced."""
    w = SR // 20
    r = np.sort([np.sqrt((x[i:i + w] ** 2).mean()) for i in range(0, len(x) - w, w)])
    return max(float(np.sqrt((r[-max(len(r) // 5, 1):] ** 2).mean())), 1e-6)


def mix(video, out, total, plan):
    """plan: {"music_stop": 3.5, "music_back": 8.0, "snore": [0, 4] or null}. Music stops for the funniest moment and comes back for
    the happy ending; the clip's own rustles and little voices carry the rest."""
    n = n_(total)
    run = subprocess.run([FF, "-loglevel", "error", "-i", str(video), "-af",
                          "highpass=f=90,acompressor=threshold=-38dB:ratio=3.5:attack=4:release=140:makeup=6,"
                          "alimiter=limit=0.35:level=false", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    own = np.frombuffer(run.stdout, np.float32).reshape(-1, 2)[:n].astype(float) if run.stdout else np.zeros((0, 2))
    own = np.pad(own, ((0, n - len(own)), (0, 0)))
    quiet = np.abs(own).max() < 1e-4
    x = own * (0 if quiet else db(-15) / _loud(own))
    stop = min(max(number(plan.get("music_stop"), total * .4), 0), total)
    back = min(max(number(plan.get("music_back"), total * .8), 0), total)
    cues = [dict(sound="music_a", start=0, length=round(stop, 2), gain=0)] if stop >= 1 else []
    if total - back >= 1 and back >= stop:
        cues.append(dict(sound="music_b", start=round(back, 2), length=round(total - back, 2), gain=0))
    if cues:
        tune = np.asarray(build(cues, total), float)
        tune = tune if tune.ndim == 2 else np.stack([tune] * 2, 1)
        tune = np.pad(tune[:n], ((0, max(0, n - len(tune))), (0, 0)))
        t = np.arange(n) / SR
        gate = np.where(t < stop, np.clip((stop - t) / .15, 0, 1), np.where(t < back, 0, 1.0))
        x = x + tune / _loud(tune) * db(-15 if quiet else -23) * gate[:, None]
    snores = plan.get("snore")
    if isinstance(snores, (list, tuple)) and len(snores) == 2:
        a, b = max(number(snores[0], 0), 0), min(number(snores[1], 0), total)
        if b - a >= 1.2:
            z = puppy_snore(total, a, b)[:n]
            z = np.pad(z, (0, n - len(z)))
            x = x + np.stack([z * .85, z], 1) / _loud(z) * db(-22)
    edge = np.interp(np.arange(n) / SR, [0, .03, total - .12, total], [0, 1, 1, 0])
    from scipy.io import wavfile
    wavfile.write(str(out), SR, (np.clip(x * edge[:, None], -1, 1) * .7 * 32767).astype(np.int16))
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cues", nargs="?"); a.add_argument("--video"); a.add_argument("--out", default="out")
    a.add_argument("--mix", type=float, help="keep the video's own sound at this many LU relative to ours, e.g. -8")
    a.add_argument("--no-music", action="store_true"); a.add_argument("--spec", action="store_true"); a.add_argument("--list", action="store_true")
    o = a.parse_args()
    if o.list or not o.cues: return print("\n".join(SOUNDS))
    with open(o.cues, encoding="utf8") as h: J = json.load(h)
    cues = J["cues"]; music = not o.no_music; total = duration(o.video) if o.video else float(J.get("length", 12))
    for c in cues:
        if c["start"] >= total: sys.exit(f"{c['sound']} starts at {c['start']} s, after the end ({total:.2f} s): fix the cue list")
    x = build(cues, total, music)
    if o.video and o.mix is not None:
        v = load(o.video); lv = meas(v)[0] if v is not None else -70.
        if lv <= -69: print("  video has no usable sound: using ours only")
        else:
            w = np.ones(len(x)); T = np.arange(len(x)) / SR
            for s, e in J.get("mute_video", []): w = np.minimum(w, np.clip(np.maximum((s - T) / .03, (T - e) / .03), 0, 1))
            v2 = np.zeros_like(x); m = min(len(v), len(x)); v2[:m] = v[:m]
            g = meas(x)[0] + o.mix - lv; print(f"  video's own sound {lv:.1f} LUFS, moved {g:+.1f} dB"); x = x + v2 * w[:, None] * db(g)
    x = np.stack([fade(x[:, i], .008, .12) for i in (0, 1)], 1)
    i, p, ok = master(x, o.out)
    if o.video:
        r = ff(["-i", o.video, "-i", o.out + ".wav", "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", o.out + ".mp4"])
        if r.returncode: sys.exit(r.stderr.decode("utf8", "replace")[-600:])
        i, p = meas(path=o.out + ".mp4"); ok = abs(i - TARGET) <= .5 and p <= TP_MAX
    f = o.out + (".mp4" if o.video else ".m4a")
    print(f"{'OK' if ok else 'FAILED TARGET'}: {f}  {i:.1f} LUFS, true peak {p:.1f} dB"); report(f, cues, music)
    if o.spec: ff(["-i", o.out + ".wav", "-lavfi", "aformat=channel_layouts=mono,showspectrumpic=s=1400x600:scale=log:fscale=log:start=50:stop=12000:drange=90", o.out + "_spec.png"])
    sys.exit(0 if ok else 1)
if __name__ == "__main__": main()

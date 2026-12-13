"""Звуковые эффекты и музыка синтезируются кодом (без внешних файлов и авторских прав)."""
import subprocess
import wave

import numpy as np

SR = 44100


def _t(d):
    return np.arange(int(SR * d)) / SR


def _env(n, a=.005, r=.5):
    e = np.ones(n)
    na = max(1, int(SR * a))
    e[:na] = np.linspace(0, 1, na)
    e *= np.exp(-np.linspace(0, 1, n) * (4 / max(r, .05)))
    return e


def boom():
    t = _t(.9)
    f = 130 * np.exp(-t * 4) + 38
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), r=.9)
    n = np.random.RandomState(1).randn(len(t)) * _env(len(t), r=.25) * .25
    return (x + n) * .9


def pop():
    t = _t(.18)
    f = 500 + 1400 * t / .18
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), r=.12) * .8


def whoosh():
    t = _t(.55)
    n = np.random.RandomState(2).randn(len(t))
    k = 60
    n = np.convolve(n, np.ones(k) / k, mode="same")
    sw = np.sin(np.pi * t / .55) ** 2
    return n * sw * 3.0


def bonk():
    t = _t(.4)
    f = 320 * np.exp(-t * 6) + 110
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) + .4 * np.sin(2 * np.pi * np.cumsum(f * 2.7) / SR)
    return x * _env(len(t), r=.3) * .55


def ding():
    t = _t(.9)
    return (np.sin(2 * np.pi * 1320 * t) + .5 * np.sin(2 * np.pi * 1980 * t)) * _env(len(t), r=.8) * .35


def fail():
    notes = [392, 370, 349, 311]
    out = []
    for i, f in enumerate(notes):
        d = .26 if i < 3 else .8
        t = _t(d)
        vib = 1 + (.03 * np.sin(2 * np.pi * 6 * t) if i == 3 else 0)
        saw = 2 * ((f * vib * t) % 1) - 1
        out.append(saw * _env(len(t), r=d) * .3)
    return np.concatenate(out)


def scare():
    t = _t(.9)
    f = 250 + 1800 * (t / .9) ** 2
    x = (2 * ((np.cumsum(f) / SR) % 1) - 1) * _env(len(t), a=.002, r=.7) * .6
    n = np.random.RandomState(4).randn(len(t)) * _env(len(t), a=.002, r=.35) * .5
    return x + n


def tss():
    rs = np.random.RandomState(6)
    out = np.zeros(int(SR * .7))
    for off, d in ((0, .12), (.18, .5)):
        t = _t(d)
        x = rs.randn(len(t)) * _env(len(t), a=.001, r=d * .8) * .5
        a = int(off * SR)
        out[a:a + len(x)] += x
    return out


SFX = {"scare": scare, "tss": tss, "boom": boom, "pop": pop, "whoosh": whoosh, "bonk": bonk, "ding": ding, "fail": fail}


def music_dark(duration, seed=7):
    n = int(SR * duration)
    t = np.arange(n + SR * 2) / SR
    out = (np.sin(2 * np.pi * 55 * t) * .5 + np.sin(2 * np.pi * 55.7 * t) * .5 + .3 * np.sin(2 * np.pi * 82.4 * t)) * (.7 + .3 * np.sin(2 * np.pi * .13 * t))
    rs = np.random.RandomState(seed)
    for k in range(int(duration / 3.5)):
        f = [440, 466.2, 349.2, 311.1][rs.randint(0, 4)]
        tt = _t(1.6)
        x = np.sin(2 * np.pi * f * tt) * _env(len(tt), r=1.5) * .12
        a = int((k * 3.5 + rs.rand() * 2) * SR)
        out[a:a + len(x)] += x
    return out[:n] * .6


def music(duration, bpm=108, seed=3):
    n = int(SR * duration)
    out = np.zeros(n + SR * 4)
    beat = 60 / bpm
    prog = [(57, [0, 3, 7]), (53, [0, 4, 7]), (48, [0, 4, 7]), (55, [0, 4, 7])]  # Am F C G
    rs = np.random.RandomState(seed)
    nb = int(duration / beat) + 4
    for b in range(nb):
        root, ch = prog[(b // 4) % 4]
        t0 = int(b * beat * SR)
        # бас
        if b % 2 == 0:
            f = 440 * 2 ** ((root - 12 - 69) / 12)
            tt = _t(beat * .9)
            x = (2 * ((f * tt) % 1) - 1) * .5 * _env(len(tt), r=beat)
            x = np.convolve(x, np.ones(8) / 8, mode="same")
            out[t0:t0 + len(x)] += x * .5
        # арпеджио
        for q in range(2):
            note = root + 12 + ch[(b * 2 + q + rs.randint(0, 2)) % 3]
            f = 440 * 2 ** ((note - 69) / 12)
            tt = _t(beat * .5)
            x = np.sin(2 * np.pi * f * tt) * _env(len(tt), r=beat * .5)
            s0 = t0 + int(q * beat * .5 * SR)
            out[s0:s0 + len(x)] += x * .22
        # хэт
        for q in range(2):
            tt = _t(.05)
            x = rs.randn(len(tt)) * _env(len(tt), r=.04) * .08
            s0 = t0 + int((q * .5 + .25) * beat * SR)
            out[s0:s0 + len(x)] += x
    return out[:n]


def decode(path):
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.float32).astype(np.float64)


def build_audio(scenes, duration, out_wav, bpm, dark=False):
    n = int(SR * duration)
    voice = np.zeros(n + SR * 2)
    fx = np.zeros(n + SR * 2)
    for s in scenes:
        for c in s["clips"]:
            v = decode(c["file"])
            a = int((s["start"] + c["t"]) * SR)
            voice[a:a + len(v)] += v[: len(voice) - a]
        sl = s["end"] - s["start"]
        ev = []
        if s.get("mood") == "scare":
            ev.append((s["start"], "scare"))
        elif s["idx"]:
            ev.append((s["start"], "whoosh"))
        if s.get("sticker"):
            ev.append((s["start"] + sl * .30, s.get("sfx") if s.get("sfx") in SFX else "pop"))
        for tt, nm in ev:
            x = SFX[nm]() * .5
            a = int(tt * SR)
            fx[a:a + len(x)] += x[: len(fx) - a]
    voice, fx = voice[:n], fx[:n]
    pk = np.abs(voice).max() or 1
    voice = voice / pk * .85
    m = (music_dark(duration) if dark else music(duration, bpm))[:n]
    blk = SR // 20
    env = np.abs(voice[: (n // blk) * blk]).reshape(-1, blk).mean(axis=1)
    env = np.clip(env / (env.max() or 1) * 3, 0, 1)
    duck = 1 - .65 * np.interp(np.arange(n), np.arange(len(env)) * blk + blk / 2, env)
    fade = np.minimum(1, np.minimum(np.arange(n) / (SR * 1.0), (n - np.arange(n)) / (SR * 1.5)))
    mix = voice + fx * .8 + m * .55 * duck * fade
    mix = np.tanh(mix * 1.1) * .95
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())

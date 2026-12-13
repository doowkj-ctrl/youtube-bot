"""Рендер видео: сцены -> кадры (Skia) -> ffmpeg. Рендер идёт параллельно кусками."""
import math
import os
import random
import subprocess
import multiprocessing as mp

import numpy as np
import skia

from . import cartoon as K
from .cartoon import C, FP, SP, clamp, ease, back, text, text_w, wrap, rrect, ell, dp

PALETTE = ["#e8501a", "#2a82c8", "#f2c14e", "#3a9a5a", "#c0507a", "#8a5ad8"]
STICKER_COL = ["#ffd93d", "#ff6b6b", "#7ee08a", "#6ad0ff", "#ff9ad5"]
GROUND = {"short": .76, "long": .76}


class Renderer:
    def __init__(self, plan, kind, out_w, out_h, fps):
        self.plan, self.kind, self.fps = plan, kind, fps
        self.vert = kind == "short"
        self.W, self.H = (900, 1600) if self.vert else (1600, 900)
        self.ow, self.oh = out_w, out_h
        K.FONT_PATH = plan["font"]
        self.hz = .70 if self.vert else .74
        self.scen = K.Scenery(self.W, self.H, self.hz)
        self.surface = skia.Surface(out_w, out_h)
        self.scenes = plan["scenes"]
        self.D = plan["duration"]
        self.feet = self.H * (.88 if self.vert else .93)
        self.cs = 1.9 if self.vert else 1.95
        vs = skia.Surface(out_w, out_h)
        vc = vs.getCanvas()
        vc.scale(out_w / self.W, out_h / self.H)
        K.draw_vignette(vc, self.W, self.H)
        self.vig = vs.makeImageSnapshot()
        self.info = skia.ImageInfo.Make(out_w, out_h, skia.kBGRA_8888_ColorType, skia.kPremul_AlphaType)
        self.buf = bytearray(out_w * out_h * 4)  # масштаб персонажей

    # ------------------------------------------------------------ вспомогательное
    def scene_at(self, t):
        for i, s in enumerate(self.scenes):
            if t < s["end"]:
                return i, s
        return len(self.scenes) - 1, self.scenes[-1]

    def cast_xy(self, s):
        """[(реплика-актёр, внешность, x, y, flip)] — персонажи слева направо, лицом друг к другу."""
        chars = self.plan.get("chars", {})
        cast = (s.get("cast") or [])[:4]
        n = len(cast)
        res = []
        side = s.get("kind", "story") != "story"
        for i, a in enumerate(cast):
            look = chars.get(a.get("id")) or {"type": "person"}
            if side:
                x, y = self.W * (.84 + .09 * i) if not self.vert else self.W * (.3 + .4 * i), self.feet
            elif self.vert:
                x = self.W * (.5 if n == 1 else .24 + .52 * i / (n - 1))
                y = self.feet - (70 if (i % 2 and n > 2) else 0)
            else:
                x = self.W * (.5 if n == 1 else .15 + .70 * i / (n - 1))
                y = self.feet
            fl = 1 if (n == 1 or i < n / 2) else -1
            res.append((a, look, x, y, fl))
        return res

    def words_at(self, s, t):
        """Возвращает (чанк слов, индекс активного слова) для субтитров."""
        ws = s["words"]
        if not ws:
            return None, 0
        n = 3 if self.vert else 8
        chunks, cur = [], []
        for w in ws:
            if cur and w.get("spk") != cur[-1].get("spk"):
                chunks.append(cur)
                cur = []
            cur.append(w)
            end_p = w["w"][-1:] in ".!?…,;:"
            chars = len(" ".join(x["w"] for x in cur))
            if len(cur) >= n or (self.vert and chars >= 13) or (end_p and len(cur) >= (2 if self.vert else 4)):
                chunks.append(cur)
                cur = []
        if cur:
            if chunks and len(cur) == 1 and len(chunks[-1]) < n + 1:
                chunks[-1] += cur
            else:
                chunks.append(cur)
        for ch in chunks:
            if t < ch[-1]["e"] + .05 or ch is chunks[-1]:
                idx = 0
                for i, w in enumerate(ch):
                    if t >= w["s"]:
                        idx = i
                return ch, idx
        return chunks[-1], len(chunks[-1]) - 1

    def talking(self, s, t):
        """(id говорящего, степень открытия рта)."""
        for w in s["words"]:
            if w["s"] <= t < w["e"] + .03:
                q = (t - w["s"]) / max(w["e"] - w["s"], .05)
                return w.get("spk"), clamp(.35 + .65 * abs(math.sin(q * math.pi * 2.4 + len(w["w"]))))
        return None, 0.0

    # ------------------------------------------------------------ главный кадр
    def frame(self, t):
        i, s = self.scene_at(t)
        l = t - s["start"]
        SL = s["end"] - s["start"]
        sx, sy = self.ow / self.W, self.oh / self.H
        cv = self.surface.getCanvas()
        cv.resetMatrix()
        cv.clear(K.C("#000000"))
        cv.scale(sx, sy)
        kind = s.get("kind", "story")
        # --- камера
        shots = [[1, 1.08, 0], [1.3 if self.vert else 1.35, 1.2 if self.vert else 1.25, 1], [1.1, 1, .5]]
        if i % 2:
            shots = shots[::-1]
        n = min(2, int(l / (SL / 3)))
        q = (l - n * SL / 3) / (SL / 3)
        za, zb, fw = shots[n]
        if kind != "story":
            za, zb, fw = 1.0, 1.06, 0
        zz = za + (zb - za) * ease(q)
        actors = self.cast_xy(s)
        spk, talk = self.talking(s, t)
        focus = next((e for e in actors if e[0].get("id") == spk), actors[0] if actors else None)
        hx, hy = (focus[2], focus[3] - 260 * self.cs) if focus else (self.W / 2, self.H / 2)
        mood = s.get("mood", "normal")
        scare = max(0.0, 1 - l / .7) if mood == "scare" else 0.0
        fx, fy = self.W / 2 + (hx - self.W / 2) * fw, self.H / 2 + (hy - self.H / 2) * fw
        cx = clamp(fx, self.W / 2 / zz, self.W - self.W / 2 / zz)
        cy = clamp(fy, self.H / 2 / zz, self.H - self.H / 2 / zz)
        kick = max(0, 1 - (l % (SL / 3)) / .25) if l > .05 else 0
        cv.save()
        sh = 1.5 + kick * (3 if kind == "story" else 8) + scare * 22
        cv.translate(self.W / 2 + math.sin(t * 41) * sh, self.H / 2 + math.cos(t * 33) * sh)
        cv.scale(zz + kick * .03 + scare * .3, zz + kick * .03 + scare * .3)
        cv.translate(-cx, -cy)
        # --- фон
        name, img = self.scen.get(s.get("bg", "city_dusk"))
        cv.save()
        cv.scale(1 / self.scen.k, 1 / self.scen.k)
        cv.drawImage(img, 0, 0, skia.SamplingOptions(skia.FilterMode.kLinear))
        cv.restore()
        K.draw_particles(cv, name, self.W, self.H, t, self.hz)
        # --- реквизит
        prop = s.get("prop")
        if prop and prop != "none" and kind == "story":
            px = self.W * (.75 if not self.vert else .2)
            py = self.feet - 8
            bounce = 0 if prop in ("fire",) else math.sin(t * 3) * 6
            K.draw_prop(cv, prop, t, px, py - bounce, 1.6 if self.vert else 1.35)
        # --- панели
        if kind == "chart":
            self.panel_chart(cv, s, l, SL)
        elif kind == "thesis":
            self.panel_thesis(cv, s, l, SL)
        elif kind == "stat":
            self.panel_stat(cv, s, l, SL, t)
        # --- актёры (сзади вперёд по y)
        for k, (a, look, x, y, fl) in enumerate(sorted(actors, key=lambda e: e[3])):
            act = a.get("act", "idle")
            emo = a.get("emo", "neutral")
            ty = look.get("type", "person")
            vx = 0
            if act in ("walk", "run") and kind == "story":
                vx = (46 if act == "run" else 26) * fl
                if ty == "zombie":
                    vx = 18 * fl
            cv.save()
            cv.translate(x + vx * l, y)
            sc = self.cs * (.85 if len(actors) >= 3 and self.vert else 1) * (0.62 if kind != "story" else 1) * (.8 if ty == "blob" else 1)
            cv.scale(sc, sc)
            speak = talk if a.get("id") == spk else 0
            K.draw_actor(cv, look, t, ph=(x * .37 + k) % 6, act=act, emo=emo, talk=speak, flip=fl)
            cv.restore()
        cv.restore()
        # --- слои поверх (экранные)
        cv.save()
        cv.resetMatrix()
        cv.drawImage(self.vig, 0, 0)
        cv.restore()
        self.fog(cv, t)
        if mood in ("creepy", "scare"):
            fl_ = .55 if math.sin(t * 37) > .94 else .30
            cv.drawRect(skia.Rect(0, 0, self.W, self.H), FP("#08001a", fl_))
            cv.save()
            cv.resetMatrix()
            cv.drawImage(self.vig, 0, 0)
            cv.restore()
        if scare > 0:
            cv.drawRect(skia.Rect(0, 0, self.W, self.H), FP("#ff1a1a", .45 * scare))
        elif l < .18 and mood != "creepy":
            cv.drawRect(skia.Rect(0, 0, self.W, self.H), FP("#ffffff", .35 * (1 - l / .18)))
        if i == 0 and l < .5:
            cv.drawRect(skia.Rect(0, 0, self.W, self.H), FP("#000000", 1 - l / .5))
        if i == len(self.scenes) - 1 and t > self.D - .6:
            cv.drawRect(skia.Rect(0, 0, self.W, self.H), FP("#000000", clamp((t - (self.D - .6)) / .6)))
        self.sticker(cv, s, l, SL)
        self.subtitles(cv, s, t)
        self.surface.readPixels(self.info, self.buf, self.ow * 4, 0, 0)
        return self.buf

    # ------------------------------------------------------------ оверлеи
    def fog(self, cv, t):
        hy = self.H * self.hz
        for k in range(2):
            off = (t * (14 + k * 9) + k * 400) % (self.W * 2) - self.W * .5
            sh = skia.Paint(Shader=K.lingrad(0, hy - 60, 0, hy + 60, [(0, "#ffffff", 0), (.5, "#ffffff", .10), (1, "#ffffff", 0)]))
            cv.save()
            cv.translate(off if k == 0 else -off * .5, 0)
            cv.drawRect(skia.Rect(-self.W, hy - 60, self.W * 3, hy + 60), sh)
            cv.restore()

    def sticker(self, cv, s, l, SL):
        st = s.get("sticker")
        if not st:
            return
        t0 = SL * .30
        dur = min(2.6, SL * .4)
        if not (t0 <= l < t0 + dur):
            return
        q = (l - t0)
        sc = back(q / .28) if q < .28 else 1.0
        if l > t0 + dur - .2:
            sc *= clamp((t0 + dur - l) / .2)
        size = 120 if self.vert else 96
        lines = wrap(st.upper(), size, self.W * .86)[:2]
        rnd = random.Random(len(st) + int(s["start"]))
        rot = rnd.uniform(-9, 9)
        col = STICKER_COL[rnd.randrange(len(STICKER_COL))]
        cx, cy = self.W / 2, self.H * (.2 if self.vert else .22)
        cv.save()
        cv.translate(cx, cy)
        cv.rotate(rot + math.sin(l * 12) * 1.5)
        cv.scale(sc, sc)
        wmax = max(text_w(x, size) for x in lines)
        h = size * 1.15 * len(lines)
        rrect(cv, -wmax / 2 - 36, -h / 2 - 18, wmax + 72, h + 36, 26, col, K.OL, 9)
        for j, ln in enumerate(lines):
            text(cv, ln, 0, -h / 2 + size * .92 + j * size * 1.15, size, "#1a1410", None, 0)
        cv.restore()

    def chapter(self, cv, s, i, l):
        if not s.get("title") or l > 3.6 or self.plan["kind"] != "long":
            return
        q = ease(l / .35) * ease((3.6 - l) / .35)
        label = f"{i + 1}. {s['title']}"
        size = 40
        w = text_w(label, size) + 60
        cv.save()
        cv.translate(-w * (1 - q), 0)
        rrect(cv, -20, 36, w + 20, 78, 20, "#ffd93d", K.OL, 6)
        text(cv, label, 28, 90, size, "#1a1410", None, 0, align="l")
        cv.restore()

    def progress(self, cv, t):
        cv.drawRect(skia.Rect(0, self.H - 8, self.W * t / self.D, self.H), FP("#ffd93d"))

    def subtitles(self, cv, s, t):
        ch, idx = self.words_at(s, t)
        if not ch:
            return
        if self.vert:
            size = 112
            words = [w["w"].upper() for w in ch]
            wid = [text_w(w, size) for w in words]
            gap = 44
            total = sum(wid) + gap * (len(words) - 1)
            sc = min(1, (self.W * .94) / total)
            x = self.W / 2 - total * sc / 2
            y = self.H * .50
            cv.save()
            cv.translate(0, y)
            cv.scale(sc, sc)
            x /= sc
            for j, (w, wd) in enumerate(zip(words, wid)):
                act = j == idx
                pop = back((t - ch[j]["s"]) / .14) if act else 1.0
                cv.save()
                cv.translate(x + wd / 2, 0)
                kk = 1.0 + (.09 * min(pop, 1.2) if act else 0)
                cv.scale(kk, kk)
                text(cv, w, 0, 0, size, "#ffe14a" if act else "#ffffff", "#000000", 20)
                cv.restore()
                x += wd + gap
            cv.restore()
        else:
            size = 46
            col = "#ffe14a" if ch[0].get("spk") not in (None, "narrator") else "#ffffff"
            line, lines = [], []
            for w in ch:
                t2 = " ".join(line + [w["w"]])
                if text_w(t2, size) > self.W * .84 and line:
                    lines.append(" ".join(line))
                    line = [w["w"]]
                else:
                    line.append(w["w"])
            lines.append(" ".join(line))
            lh = size * 1.22
            y0 = self.H - 34 - lh * (len(lines) - 1)
            for j, ln in enumerate(lines):
                text(cv, ln, self.W / 2, y0 + j * lh, size, col, "#000000", 11)

    # ------------------------------------------------------------ панели
    def panel_rect(self):
        if self.vert:
            return 60, 130, self.W - 120, self.H * .46
        return 90, 110, self.W * .58, self.H * .68

    def panel_bg(self, cv, title):
        x, y, w, h = self.panel_rect()
        rrect(cv, x + 8, y + 10, w, h, 30, "#000000", None, op=.25)
        rrect(cv, x, y, w, h, 30, "#fff8e4", K.OL, 8)
        if title:
            size = 46 if not self.vert else 50
            for j, ln in enumerate(wrap(title, size, w - 60)[:2]):
                text(cv, ln, x + w / 2, y + 66 + j * size * 1.1, size, "#1a1410", None, 0)
        return x, y, w, h

    def panel_chart(self, cv, s, l, SL):
        ch = s.get("chart") or {}
        labels = [str(x) for x in (ch.get("labels") or [])][:5]
        vals = []
        for v in (ch.get("values") or [])[:5]:
            try:
                vals.append(float(v))
            except Exception:
                vals.append(1.0)
        n = min(len(labels), len(vals))
        x, y, w, h = self.panel_bg(cv, ch.get("title") or s.get("title"))
        if n == 0:
            return
        labels, vals = labels[:n], vals[:n]
        vmax = max(vals) or 1
        base = y + h - 90
        top = y + 150
        bw = (w - 80) / n
        unit = ch.get("unit", "")
        for j in range(n):
            q = ease((l - .4 - j * .45) / .9)
            bh = (base - top) * vals[j] / vmax * q
            bx = x + 40 + j * bw + bw * .12
            rrect(cv, bx, base - bh, bw * .76, max(bh, 2), 12, PALETTE[j % len(PALETTE)], K.OL, 6)
            val = vals[j] * q
            vs = f"{val:.0f}" if abs(vals[j]) >= 10 or vals[j] == int(vals[j]) else f"{val:.1f}"
            if q > .02:
                text(cv, vs + (unit if unit in ("%", "°") else ""), bx + bw * .38, base - bh - 14, 40, "#1a1410", None, 0)
            lab = wrap(labels[j], 28 if n > 3 else 32, bw * .95)[:2]
            for k2, ln in enumerate(lab):
                text(cv, ln, bx + bw * .38, base + 38 + k2 * 32, 28 if n > 3 else 32, "#1a1410", None, 0)

    def panel_thesis(self, cv, s, l, SL):
        pts = [str(p) for p in (s.get("points") or [])][:4]
        x, y, w, h = self.panel_bg(cv, s.get("title"))
        if not pts:
            return
        size = 40 if not self.vert else 44
        rowh = (h - 150) / len(pts)
        for j, p in enumerate(pts):
            q = back((l - .5 - j * (SL * .7 / len(pts))) / .35)
            if q <= 0:
                continue
            cv.save()
            cv.translate(x + 30, y + 150 + j * rowh)
            cv.scale(clamp(q, 0, 1.15), clamp(q, 0, 1.15))
            ell(cv, 36, rowh * .38, 34, 34, PALETTE[j % len(PALETTE)], K.OL, 6)
            text(cv, str(j + 1), 36, rowh * .38 + 14, 40, "#ffffff", K.OL, 5)
            for k2, ln in enumerate(wrap(p, size, w - 190)[:2]):
                text(cv, ln, 92, rowh * .38 + 12 + k2 * size * 1.05 - (size * .5 if len(p) > 28 else 0), size, "#1a1410", None, 0, align="l")
            cv.restore()

    def panel_stat(self, cv, s, l, SL, t):
        st = s.get("stat") or {}
        x, y, w, h = self.panel_rect()
        cx, cy = x + w / 2, y + h / 2
        for k in range(14):
            a = k * (2 * math.pi / 14) + t * .25
            a2 = a + .11
            R = max(w, h)
            dp(cv, f"M{cx} {cy}L{cx+R*math.cos(a):.0f} {cy+R*math.sin(a):.0f}L{cx+R*math.cos(a2):.0f} {cy+R*math.sin(a2):.0f}z",
               "#ffd93d", None, op=.22)
        ell(cv, cx, cy, w * .46, h * .46, "#fff8e4", K.OL, 8)
        val = str(st.get("value", "?"))
        try:
            num = float(val.replace(",", ".").replace(" ", ""))
            q = ease(l / min(2.5, SL * .4))
            shown = f"{num * q:.0f}" if num == int(num) else f"{num * q:.1f}"
        except Exception:
            shown = val if l > .4 else ""
        unit = str(st.get("unit", ""))
        big = 190 if not self.vert else 170
        while text_w(shown + unit, big) > w * .78 and big > 60:
            big -= 8
        sc = back(l / .4)
        cv.save()
        cv.translate(cx, cy + big * .15)
        cv.scale(sc, sc)
        text(cv, shown + unit, 0, 0, big, "#e8501a", K.OL, 14)
        cv.restore()
        for j, ln in enumerate(wrap(str(st.get("label", "")), 40, w * .7)[:3]):
            text(cv, ln, cx, cy + big * .15 + 62 + j * 44, 40, "#1a1410", None, 0)


# ---------------------------------------------------------------- параллельный рендер
_R = None


def _init(plan, kind, ow, oh, fps):
    global _R
    _R = Renderer(plan, kind, ow, oh, fps)


def _seg(args):
    idx, f0, f1, path, ow, oh, fps = args
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{ow}x{oh}",
           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-pix_fmt", "yuv420p", "-threads", "2", path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(f0, f1):
        p.stdin.write(_R.frame(f / fps))
    p.stdin.close()
    p.wait()
    return idx, path


def render_video(plan, kind, out_path, tmpdir, ow, oh, fps, procs=None):
    D = plan["duration"]
    total = int(math.ceil(D * fps))
    procs = procs or max(1, min(os.cpu_count() or 2, 4))
    nseg = max(procs * 2, 4)
    bounds = np.linspace(0, total, nseg + 1).astype(int)
    jobs = [(k, int(bounds[k]), int(bounds[k + 1]), os.path.join(tmpdir, f"seg{k:02d}.mp4"), ow, oh, fps)
            for k in range(nseg) if bounds[k + 1] > bounds[k]]
    ctx = mp.get_context("fork")
    with ctx.Pool(procs, initializer=_init, initargs=(plan, kind, ow, oh, fps)) as pool:
        done = 0
        for idx, _ in pool.imap_unordered(_seg, jobs):
            done += 1
            print(f"  сегмент {done}/{len(jobs)} готов", flush=True)
    lst = os.path.join(tmpdir, "list.txt")
    with open(lst, "w") as f:
        for j in jobs:
            f.write(f"file '{j[3]}'\n")
    silent = os.path.join(tmpdir, "silent.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", silent], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", silent, "-i", plan["audio"], "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_path], check=True)


def render_thumbnail(plan, kind, path, title):
    r = Renderer(plan, "long", 1280, 720, 24)
    s = r.scenes[0]
    s["words"] = []
    s["sticker"] = ""
    r.progress = lambda *a: None
    r.chapter = lambda *a: None
    t = s["start"] + (s["end"] - s["start"]) * .6
    r.frame(t)
    surf = r.surface
    cv = surf.getCanvas()
    cv.resetMatrix()
    K.FONT_PATH = plan["font"]
    cv.drawRect(skia.Rect(0, 0, 1280, 720), skia.Paint(Shader=K.lingrad(0, 0, 0, 720, [(0, "#000000", .65), (.5, "#000000", 0)])))
    size = 92
    lines = wrap(title.upper(), size, 1160)[:3]
    while len(lines) > 2 and size > 60:
        size -= 8
        lines = wrap(title.upper(), size, 1160)[:3]
    for j, ln in enumerate(lines):
        text(cv, ln, 640, 100 + j * size * 1.08, size, "#ffe14a", "#000000", 16)
    surf.makeImageSnapshot().save(path, skia.kJPEG, 90)

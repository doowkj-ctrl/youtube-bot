"""Мультяшный движок на Skia: персонажи, фоны, реквизит.
Стиль повторяет эталонное видео: плоские формы, толстый тёмный контур, большие глаза.
Все координаты логические (1600x900 для Long, 900x1600 для Shorts)."""
import functools
import math
import random
import re

import skia

OL = "#1a1410"


# ---------------------------------------------------------------- базовые утилиты
def C(h, a=1.0):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return skia.Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(255 * a))


@functools.lru_cache(maxsize=2048)
def FP(color, a=1.0):
    p = skia.Paint(AntiAlias=True, Color=C(color, a))
    return p


@functools.lru_cache(maxsize=2048)
def SP(color, w, a=1.0):
    p = skia.Paint(AntiAlias=True, Color=C(color, a), Style=skia.Paint.kStroke_Style,
                   StrokeWidth=w, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
    return p


_tok = re.compile(r"[MmLlHhVvQqTtCcZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


@functools.lru_cache(maxsize=4096)
def P(d):
    """Мини-парсер SVG-путей (M L H V Q T C Z, абсолютные и относительные)."""
    path = skia.Path()
    tk = _tok.findall(d)
    i = 0
    cmd = "M"
    x = y = sx = sy = 0.0
    lq = None
    while i < len(tk):
        if tk[i].isalpha():
            cmd = tk[i]
            i += 1
            if cmd in "Zz":
                path.close()
                x, y = sx, sy
                continue
        r = cmd.islower()
        c = cmd.upper()

        def n():
            nonlocal i
            v = float(tk[i])
            i += 1
            return v

        ox, oy = (x, y) if r else (0.0, 0.0)
        if c == "M":
            x, y = n() + ox, n() + oy
            sx, sy = x, y
            path.moveTo(x, y)
            cmd = "l" if r else "L"
            lq = None
        elif c == "L":
            x, y = n() + ox, n() + oy
            path.lineTo(x, y)
            lq = None
        elif c == "H":
            x = n() + ox
            path.lineTo(x, y)
            lq = None
        elif c == "V":
            y = n() + oy
            path.lineTo(x, y)
            lq = None
        elif c == "Q":
            a, b, e, f = n() + ox, n() + oy, n() + ox, n() + oy
            path.quadTo(a, b, e, f)
            lq = (a, b)
            x, y = e, f
        elif c == "T":
            a, b = (2 * x - lq[0], 2 * y - lq[1]) if lq else (x, y)
            e, f = n() + ox, n() + oy
            path.quadTo(a, b, e, f)
            lq = (a, b)
            x, y = e, f
        elif c == "C":
            a, b, e, f, g, h = n() + ox, n() + oy, n() + ox, n() + oy, n() + ox, n() + oy
            path.cubicTo(a, b, e, f, g, h)
            x, y = g, h
            lq = None
        else:
            raise ValueError("path cmd " + cmd)
    return path


def dp(cv, d, fill=None, stroke=None, sw=4, op=1.0):
    p = P(d)
    if fill:
        cv.drawPath(p, FP(fill, op))
    if stroke:
        cv.drawPath(p, SP(stroke, sw, op))


def ell(cv, cx, cy, rx, ry, fill=None, stroke=None, sw=4, op=1.0):
    r = skia.Rect(cx - rx, cy - ry, cx + rx, cy + ry)
    if fill:
        cv.drawOval(r, FP(fill, op))
    if stroke:
        cv.drawOval(r, SP(stroke, sw, op))


def rrect(cv, x, y, w, h, rad, fill=None, stroke=None, sw=4, op=1.0):
    r = skia.RRect.MakeRectXY(skia.Rect(x, y, x + w, y + h), rad, rad)
    if fill:
        cv.drawRRect(r, FP(fill, op))
    if stroke:
        cv.drawRRect(r, SP(stroke, sw, op))


def lingrad(x0, y0, x1, y1, stops):
    cols = [C(c, a) for _, c, a in stops]
    pos = [s for s, _, _ in stops]
    return skia.GradientShader.MakeLinear([(x0, y0), (x1, y1)], cols, pos)


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def ease(q):
    q = clamp(q)
    return q * q * (3 - 2 * q)


def back(q):  # easeOutBack — «выпрыгивание»
    q = clamp(q)
    c1 = 1.70158
    return 1 + (c1 + 1) * (q - 1) ** 3 + c1 * (q - 1) ** 2


_fonts = {}
FONT_PATH = None


def font(size):
    key = round(size)
    if key not in _fonts:
        tf = skia.Typeface.MakeFromFile(FONT_PATH) if FONT_PATH else skia.Typeface("DejaVu Sans", skia.FontStyle.Bold())
        _fonts[key] = skia.Font(tf, key)
    return _fonts[key]


def text_w(s, size):
    return font(size).measureText(s)


def text(cv, s, x, y, size, fill="#ffffff", outline=OL, ow=0, align="c", op=1.0):
    f = font(size)
    w = f.measureText(s)
    if align == "c":
        x -= w / 2
    elif align == "r":
        x -= w
    if ow:
        sp = skia.Paint(AntiAlias=True, Color=C(outline, op), Style=skia.Paint.kStroke_Style,
                        StrokeWidth=ow, StrokeJoin=skia.Paint.kRound_Join)
        cv.drawString(s, x, y, f, sp)
    cv.drawString(s, x, y, f, FP(fill, op))
    return w


def wrap(s, size, maxw):
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if text_w(t, size) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- персонажи
SKIN = "#f6dfae"
HAIR = {
    "short": "M-64 -14Q-76 -84 0 -88Q76 -84 64 -14Q44 -54 0 -52Q-44 -54 -64 -14z",
    "spiky": "M-66 -10L-60 -90L-30 -64L-8 -102L16 -66L46 -94L58 -58L68 -10Q40 -54 0 -50Q-40 -54 -66 -10z",
    "long": "M-70 80Q-92 -92 0 -92Q92 -92 70 80Q60 -4 52 -26Q0 -66 -52 -26Q-60 -4 -70 80z",
    "ponytail": "M-64 -14Q-76 -84 0 -88Q76 -84 64 -14Q44 -54 0 -52Q-44 -54 -64 -14zM60 -50Q104 -40 92 40Q80 -10 58 -30z",
    "bun": "M-64 -14Q-76 -84 0 -88Q76 -84 64 -14Q44 -54 0 -52Q-44 -54 -64 -14z",
    "bald": "",
}


def draw_person(cv, o, t, ph=0.0, act="idle", emo="neutral", talk=0.0, flip=1, **_):
    """Тонкие персонажи в стиле «историй»: большая голова, глаза-точки, тонкий контур."""
    z = o.get("type") == "zombie"
    skin = "#a9c79a" if z else o.get("skin") or SKIN
    top, bot = o.get("top", "#6a7a9a"), o.get("bottom", "#3a3f55")
    hair, acc = o.get("hair_color", "#3a2a1a"), o.get("acc", "none")
    mv = act in ("walk", "run")
    w = t * (3 if z else (8 if act == "run" else 5.5)) + ph
    bob = abs(math.sin(w)) * (5 if z else 9) if mv else math.sin(t * 2 + ph) * 2.5
    if act == "panic":
        bob = abs(math.sin(t * 14)) * 10
    if act == "jump":
        bob = abs(math.sin(t * 5 + ph)) * 70
    lean = (6 + math.sin(w) * 2) if mv else (math.sin(t * .8 + ph) * 3 if z else math.sin(t * 1.1 + ph) * 1.2)
    if act == "panic":
        lean = math.sin(t * 18) * 5
    cv.save()
    cv.scale(flip, 1)
    ell(cv, 0, 4, 66, 12, "#000000", None, op=.28)
    cv.translate(0, -bob)
    cv.rotate(lean)
    if acc == "backpack":
        rrect(cv, -62, -212, 40, 80, 12, "#7a4a2a", OL, 3)
    # ноги
    skirt = o.get("skirt")
    for d in (-1, 1):
        a = 0
        lf = 0
        if mv:
            c = math.sin(w + (0 if d > 0 else math.pi))
            a = c * (10 if z else 26)
            lf = max(0, math.cos(w + (0 if d > 0 else math.pi))) * 10
        cv.save()
        cv.translate(d * 20, -112 - lf)
        cv.rotate(a)
        rrect(cv, -11, 0, 22, 100, 8, skin if skirt else bot, OL, 3)
        ell(cv, 6, 98, 21, 10, "#2a2a30", OL, 3)
        cv.restore()
    rrect(cv, -46, -224, 92, 116, 24, top, OL, 3)
    if skirt:
        dp(cv, "M-48 -128H48L66 -62H-66z", bot, OL, 3)
    if o.get("zip"):
        dp(cv, "M0 -222V-110", None, "#ffffff", 3, .5)
    if acc == "chain":
        dp(cv, "M-26 -222Q0 -176 26 -222", None, "#e0b43a", 5)
        ell(cv, 0, -186, 7, 7, "#e0b43a", OL, 2)
    if acc == "scarf":
        rrect(cv, -34, -236, 68, 22, 10, "#c0392b", OL, 3)
    if z:
        dp(cv, "M-30 -190L-12 -170L-30 -150M18 -140L36 -120", None, "#5a4a3a", 4)
    rrect(cv, -12, -240, 24, 22, 6, skin, OL, 3)
    # руки
    for d in (-1, 1):
        if z:
            ang = -d * (80 + 6 * math.sin(w * 1.3))
        elif act == "panic":
            ang = -d * (150 + 20 * math.sin(t * 20 + d))
        elif act == "jump":
            ang = -d * (160 + 10 * math.sin(t * 10))
        elif act == "point" and d > 0:
            ang = -d * 92
        elif mv:
            ang = -d * math.sin(w - .5) * 28
        else:
            ang = math.sin(t * 1.7 + ph + d) * d * 3 - d * 14 * max(0, math.sin(t * .55 + ph)) ** 3
        cv.save()
        cv.translate(d * 52, -212)
        cv.rotate(ang)
        rrect(cv, -9, 0, 18, 100, 9, top, OL, 3)
        ell(cv, 0, 104, 11, 11, skin, OL, 3)
        cv.restore()
    # голова
    hw = math.sin(t * 1.3 + ph) * 4 - lean * .4
    if z:
        hw = math.sin(t * 2 + ph) * 8
    if act == "panic":
        hw = math.sin(t * 25) * 7
    cv.save()
    cv.translate(0, -300)
    cv.rotate(hw)
    hp = HAIR.get(o.get("hair", "short"), HAIR["short"])
    if o.get("hair") == "long":
        dp(cv, hp, hair, OL, 3)
    ell(cv, 0, 0, 66, 74, skin, OL, 3)
    if o.get("hair") == "bun":
        ell(cv, 0, -92, 26, 22, hair, OL, 3)
    if hp and o.get("hair") != "long":
        dp(cv, hp, hair, OL, 3)
    elif hp:
        dp(cv, "M-64 -14Q-70 -80 0 -84Q70 -80 64 -14Q40 -50 0 -48Q-40 -50 -64 -14z", hair, OL, 3)
    if acc == "cap":
        dp(cv, "M-68 -30Q-68 -96 0 -98Q68 -96 68 -30z", "#c84a3a", OL, 3)
        dp(cv, "M20 -34H100Q96 -18 30 -18z", "#c84a3a", OL, 3)
    for sx in (-1, 1):
        ell(cv, sx * 68, 6, 9, 16, skin, OL, 3)
    ch = "#7a9a6a" if z else "#f0a090"
    ell(cv, -40, 30, 12, 8, ch, None, op=.35)
    ell(cv, 40, 30, 12, 8, ch, None, op=.35)
    big = emo in ("shock", "panic")
    er = 19 if big else 15
    bt = (t * .45 + ph * .37) % 1
    blink = (1 - abs(bt - .0225) / .0225) if bt < .045 else 0
    lx, ly = math.sin(t * .7 + ph) * 4, math.sin(t * .5 + ph * 2) * 1.5
    for ex in (-26, 26):
        if emo == "dizzy":
            dp(cv, f"M{ex-12} -16L{ex+12} 8M{ex+12} -16L{ex-12} 8", None, OL, 5)
        elif emo == "happy":
            dp(cv, f"M{ex-14} 2Q{ex} -16 {ex+14} 2", None, OL, 5)
        else:
            ell(cv, ex, -6, er, max(er * (1 - .9 * blink), 2), "#d8e0a0" if z else "#ffffff", OL, 3)
            if blink < .6:
                ell(cv, ex + lx, -6 + ly, 4 if big else 6.5, 4 if big else 6.5, "#111111")
        if emo == "smug":
            dp(cv, f"M{ex-17} -8H{ex+17}V-26H{ex-17}z", skin, None)
            dp(cv, f"M{ex-17} -8H{ex+17}", None, OL, 4)
    bw = 4
    if emo == "angry" or (z and emo == "neutral"):
        dp(cv, "M-46 -34Q-30 -30 -12 -20M46 -34Q30 -30 12 -20", None, hair, bw)
    elif emo == "sad":
        dp(cv, "M-46 -20Q-30 -30 -12 -38M46 -20Q30 -30 12 -38", None, hair, bw)
    elif emo in ("shock", "panic"):
        dp(cv, "M-44 -40Q-28 -52 -10 -40M44 -40Q28 -52 10 -40", None, hair, bw)
    else:
        dp(cv, "M-44 -30Q-28 -40 -10 -30M44 -30Q28 -40 10 -30", None, hair, bw)
    dp(cv, "M3 10Q10 22 0 24", None, "#b08a60", 3)
    if talk > .08:
        ell(cv, 0, 44, 13 + 4 * talk, 3 + 14 * talk, "#6a1818", OL, 3)
    elif emo in ("happy", "dizzy"):
        dp(cv, "M-20 38Q0 62 20 38Q0 44 -20 38z", "#7a1f2a", OL, 3)
    elif emo in ("shock", "panic"):
        ell(cv, 0, 48, 9, 13, "#5a1818", OL, 3)
    elif emo in ("sad", "angry"):
        dp(cv, "M-14 50Q0 38 14 50", None, OL, 4)
    elif emo == "smug":
        dp(cv, "M-14 44Q4 54 20 36", None, OL, 4)
    else:
        dp(cv, "M-12 44H12", None, OL, 4)
    if acc == "glasses":
        for sx in (-26, 26):
            ell(cv, sx, -6, 23, 21, "#bfe6f2", OL, 3, op=.3)
            ell(cv, sx, -6, 23, 21, None, OL, 3)
        dp(cv, "M-4 -6H4", None, OL, 3)
    cv.restore()
    cv.restore()
    if emo in ("shock", "panic", "angry", "dizzy"):
        sc = 1 + .1 * math.sin(t * 10)
        cv.save()
        cv.translate(flip * 80, -420 - bob)
        cv.scale(sc, sc)
        if emo == "shock":
            text(cv, "!", 0, 0, 80, "#ffd93d", OL, 8)
        elif emo == "panic":
            dp(cv, "M0 -20Q16 4 0 14Q-16 4 0 -20z", "#7ad0e8", OL, 3)
        elif emo == "angry":
            dp(cv, "M-14 -14L-4 -4M14 -14L4 -4M-14 14L-4 4M14 14L4 4", None, "#d93a3a", 6)
        else:
            text(cv, "★", 0, 10, 56, "#ffd93d", OL, 5)
        cv.restore()


def draw_shadow(cv, o, t, ph=0.0, talk=0.0, flip=1, act="idle", **_):
    cv.save()
    cv.scale(flip, 1)
    sway = math.sin(t * 1.2 + ph) * 6
    cv.translate(0, math.sin(t * 2 + ph) * 3)
    cv.rotate(sway * .3)
    dp(cv, "M-50 0Q-70 -200 -40 -300Q0 -380 40 -300Q70 -200 50 0Q20 -20 0 0Q-20 -20 -50 0z", "#07070d", "#2a2a40", 3)
    dp(cv, "M-48 -230Q-120 -150 -110 -40M48 -230Q120 -150 110 -40", None, "#07070d", 18)
    g = .7 + .3 * math.sin(t * 6)
    for ex in (-18, 18):
        ell(cv, ex, -310, 11, 7 + 5 * talk, "#ffffff", None, op=g)
    ell(cv, 0, -320, 50, 40, "#ffffff", None, op=.04)
    cv.restore()


def draw_ghost(cv, o, t, ph=0.0, talk=0.0, flip=1, **_):
    cv.save()
    cv.scale(flip, 1)
    cv.translate(0, -50 - math.sin(t * 2 + ph) * 18)
    wv = math.sin(t * 4) * 8
    dp(cv, f"M-70 0Q-80 -250 0 -260Q80 -250 70 0Q50 {20+wv} 35 0Q15 {-14-wv} 0 0Q-15 {20+wv} -35 0Q-50 {-14-wv} -70 0z", "#f4f6ff", OL, 4)
    for ex in (-26, 26):
        ell(cv, ex, -170, 11, 17, "#111122")
    ell(cv, 0, -120, 12 + 4 * talk, 8 + 18 * talk, "#111122")
    cv.restore()


def draw_blob(cv, o, t, ph=0.0, emo="neutral", talk=0.0, flip=1, **_):
    sq = 1 + .08 * math.sin(t * 3 + ph)
    cv.save()
    cv.scale(flip, 1)
    ell(cv, 0, 4, 90, 14, "#000000", None, op=.3)
    cv.scale(2 - sq, sq)
    col = o.get("skin", "#7ad06a")
    dp(cv, "M-110 0Q-120 -120 -50 -190Q0 -230 50 -190Q120 -120 110 0z", col, OL, 6)
    dp(cv, "M-90 -40Q-96 -120 -50 -170", None, "#ffffff", 10, .3)
    for ex in (-36, 36):
        ell(cv, ex, -130, 24, 30 * (1 - .9 * (1 if (t * .5 + ph) % 1 < .04 else 0)), "#ffffff", OL, 5)
        ell(cv, ex + 4, -128, 10, 10, "#1a1410")
    dp(cv, "M-14 -150L-6 -190M14 -150L6 -190", None, OL, 5)
    if talk > .08:
        ell(cv, 0, -82, 28, 6 + 26 * talk, "#5a1818", OL, 4)
    elif emo in ("happy", "dizzy"):
        dp(cv, "M-40 -92Q0 -50 40 -92z", "#5a1818", OL, 5)
    else:
        dp(cv, "M-30 -82Q0 -66 30 -82", None, OL, 6)
    cv.restore()


def draw_robot(cv, o, t, ph=0.0, emo="neutral", talk=0.0, flip=1, **_):
    cv.save()
    cv.scale(flip, 1)
    ell(cv, 0, 4, 80, 12, "#000000", None, op=.3)
    b = math.sin(t * 3 + ph) * 3
    cv.translate(0, -b)
    rrect(cv, -50, -90, 100, 30, 8, "#6a7a8a", OL, 5)
    for sx in (-35, 35):
        rrect(cv, sx - 12, -62, 24, 62, 6, "#5a6a7a", OL, 5)
    rrect(cv, -64, -210, 128, 130, 18, o.get("tunic", "#8aa0b8"), OL, 6)
    rrect(cv, -50, -190, 100, 56, 10, "#10202e", OL, 4)
    on = (math.sin(t * 3 + ph) > -.8)
    for ex in (-24, 24):
        ell(cv, ex, -164, 12, 12 if on else 2, "#6aff9a" if emo != "angry" else "#ff5a5a")
    if talk > .08:
        rrect(cv, -22, -144, 44, 6 + 12 * talk, 3, "#6aff9a")
    else:
        dp(cv, "M-22 -142H22", None, "#6aff9a", 5)
    dp(cv, "M0 -210V-250", None, OL, 5)
    ell(cv, 0, -256, 9, 9, "#ff5a5a" if int(t * 2) % 2 else "#ffd93d", OL, 4)
    for sx in (-1, 1):
        cv.save()
        cv.translate(sx * 76, -190)
        cv.rotate(-sx * (14 + 10 * math.sin(t * 2 + ph)))
        rrect(cv, -9, 0, 18, 80, 8, "#6a7a8a", OL, 4)
        cv.restore()
    cv.restore()


def draw_actor(cv, look, t, **kw):
    """look — словарь внешности из сценария (type: person/zombie/shadow/ghost/blob/robot)."""
    ty = look.get("type", "person")
    fn = {"shadow": draw_shadow, "ghost": draw_ghost, "blob": draw_blob, "robot": draw_robot}.get(ty, draw_person)
    fn(cv, look, t, **kw)


# ---------------------------------------------------------------- реквизит
def draw_prop(cv, name, t, x, y, s=1.0):
    cv.save()
    cv.translate(x, y)
    cv.scale(s, s)
    if name == "fire":
        dp(cv, "M-70 0L70 -14M-70 -14L70 0", None, "#5a3b24", 14)
        ell(cv, 0, -40, 150, 110, "#ffb04a", None, op=.12)
        for i, (c, k) in enumerate((("#e8501a", 1.0), ("#ff9a2a", .72), ("#ffe08a", .42))):
            f = 1 + .12 * math.sin(t * 9 + i)
            g = 1 + .2 * math.sin(t * 7 + i * 2)
            cv.save()
            cv.scale(k * f, k * g)
            dp(cv, "M0 -130Q50 -70 44 -20Q30 6 0 6Q-30 6 -44 -20Q-50 -70 0 -130z", c, OL, 4 / max(k, .5))
            cv.restore()
    elif name == "car":
        dp(cv, "M-170 -30Q-170 -80 -110 -84L-70 -130Q-50 -150 -10 -150H70Q110 -150 130 -84Q180 -80 180 -30z", "#c0392b", OL, 6)
        dp(cv, "M-60 -120L-92 -84H-4V-122zM10 -122V-84H112L84 -122z", "#bfe6f2", OL, 4)
        for wx in (-100, 100):
            ell(cv, wx, -22, 34, 34, "#222222", OL, 5)
            ell(cv, wx, -22, 14, 14, "#aaaaaa", OL, 3)
    elif name == "table":
        rrect(cv, -190, -150, 380, 24, 8, "#b88a50", OL, 6)
        for sx in (-160, 140):
            rrect(cv, sx, -126, 22, 126, 6, "#8a6234", OL, 5)
    elif name == "pizza":
        dp(cv, "M-90 -120Q0 -190 90 -120L0 20z", "#f2c14e", OL, 6)
        dp(cv, "M-90 -120Q0 -190 90 -120", None, "#c9812a", 16)
        for px, py in ((-30, -100), (30, -90), (0, -50), (-8, -120)):
            ell(cv, px, py, 12, 12, "#c0392b", OL, 3)
    elif name == "rocket":
        r = math.sin(t * 20) * 4
        dp(cv, "M-26 -20Q-20 40 0 70Q20 40 26 -20z", "#ffb04a", None, op=.9 + r * .01)
        dp(cv, "M0 -230Q50 -160 40 -20H-40Q-50 -160 0 -230z", "#e8e8f0", OL, 6)
        ell(cv, 0, -140, 18, 18, "#7ad0e8", OL, 5)
        dp(cv, "M-40 -50L-70 0L-40 -20zM40 -50L70 0L40 -20z", "#c0392b", OL, 5)
    elif name == "clock":
        ell(cv, 0, -100, 80, 80, "#fffbe8", OL, 7)
        a = t * 3
        dp(cv, f"M0 -100L{50*math.sin(a):.1f} {-100-50*math.cos(a):.1f}", None, OL, 7)
        dp(cv, f"M0 -100L{32*math.sin(a/12):.1f} {-100-32*math.cos(a/12):.1f}", None, OL, 9)
        ell(cv, 0, -100, 7, 7, OL)
    elif name == "bulb":
        g = 1 + .08 * math.sin(t * 6)
        ell(cv, 0, -130, 100 * g, 100 * g, "#ffe08a", None, op=.25)
        dp(cv, "M-40 -90Q-70 -150 -30 -190Q0 -214 30 -190Q70 -150 40 -90z", "#ffe86a", OL, 6)
        rrect(cv, -26, -92, 52, 34, 8, "#aab", OL, 5)
    elif name == "phone":
        rrect(cv, -44, -190, 88, 170, 16, "#222a3a", OL, 6)
        rrect(cv, -36, -176, 72, 134, 8, "#6ad0ff", None)
        ell(cv, 0, -30, 7, 7, "#888888")
    elif name == "cat":
        ell(cv, 0, -50, 52, 40, "#f0a050", OL, 5)
        ell(cv, 52, -86, 30, 28, "#f0a050", OL, 5)
        dp(cv, "M36 -108L40 -140L56 -112zM64 -112L78 -140L82 -104z", "#f0a050", OL, 4)
        ell(cv, 60, -88, 4, 5, OL)
        ell(cv, 74, -88, 4, 5, OL)
        dp(cv, f"M-50 -50Q-90 {-80+10*math.sin(t*4):.0f} -70 -120", None, "#f0a050", 12)
    elif name == "coin":
        w = abs(math.cos(t * 3))
        ell(cv, 0, -100, 60 * w + 4, 60, "#ffd93d", OL, 6)
        text(cv, "$", 0, -80, 70 * max(.2, w), "#a8761a", None, 0)
    elif name == "book":
        dp(cv, "M-90 -20L-90 -140Q-40 -156 0 -130Q40 -156 90 -140L90 -20Q40 -36 0 -10Q-40 -36 -90 -20z", "#f8f0d8", OL, 6)
        dp(cv, "M0 -130L0 -10", None, OL, 5)
    cv.restore()


# ---------------------------------------------------------------- фоны
THEMES = {
    # name: (sky top, sky bottom, ground top, ground bottom, deco)
    "city_dusk": ("#3a1f4a", "#ff7a3d", "#2a2030", "#1c1430", "city"),
    "city_day": ("#4a7ac0", "#ffe0b0", "#4a4a52", "#32323c", "city"),
    "night": ("#070a1c", "#1c2a4a", "#10241c", "#0a1612", "trees"),
    "forest": ("#5a9ac0", "#d8f0d0", "#4a8a3a", "#2e5e2a", "trees"),
    "desert": ("#4a8ac8", "#ffe9b8", "#d9a860", "#b0803a", "dunes"),
    "beach": ("#3a9ad8", "#c8f0ff", "#f0d890", "#d4b468", "sea"),
    "space": ("#05030f", "#1a1046", "#4a4a5c", "#2a2a38", "space"),
    "room": ("#d8c8a8", "#e8dcc0", "#8a6234", "#5e4020", "room"),
    "lab": ("#9ad0d8", "#d8f0f0", "#6a7a82", "#46555e", "lab"),
    "snow": ("#8ab0d8", "#f0f8ff", "#f4f8ff", "#c8d8ea", "mount"),
    "school": ("#b8cce0", "#eef3f8", "#f2f6fb", "#d6e0ec", "blocks"),
    "garages": ("#b8cce0", "#eef3f8", "#f2f6fb", "#d6e0ec", "garages"),
    "classroom": ("#e6dab4", "#efe6c8", "#b08a50", "#8a6a38", "classroom"),
    "city_night": ("#05060f", "#1a2040", "#16161e", "#0e0e16", "city"),
    "dark_room": ("#14142a", "#1c1c36", "#2a2018", "#16100c", "darkroom"),
    "corridor": ("#1e3a3a", "#28484a", "#2a2a2a", "#161616", "corridor"),
}
ALIASES = {"office": "room", "kitchen": "room", "home": "room", "school": "room", "city": "city_day",
           "mountains": "snow", "ocean": "beach", "jungle": "forest", "camp": "night", "moon": "space",
           "cosmos": "space", "street": "city_day", "yard": "garages", "courtyard": "garages",
           "bedroom": "dark_room", "hallway": "corridor", "forest_night": "night", "cemetery": "night", "basement": "corridor"}


def theme_of(name):
    name = ALIASES.get(name, name)
    return name if name in THEMES else "city_dusk"


def draw_static_bg(cv, name, W, H, hz):
    top, bot, g1, g2, deco = THEMES[name]
    hy = H * hz
    sp = skia.Paint(Shader=lingrad(0, 0, 0, hy, [(0, top, 1), (1, bot, 1)]))
    cv.drawRect(skia.Rect(0, 0, W, hy + 2), sp)
    rnd = random.Random(hash(name) % 9973)
    if deco == "space" or name in ("night", "city_night", "darkroom"):
        for _ in range(110 if W > H else 90):
            cv.drawCircle(rnd.random() * W, rnd.random() * hy, rnd.uniform(1, 3.2), FP("#ffffff", rnd.uniform(.4, 1)))
    if name == "night" or name == "space":
        cx, cy = (W * .78, hy * .3) if W > H else (W * .7, hy * .22)
        cv.drawCircle(cx, cy, min(W, H) * .075, FP("#fff6d0"))
        cv.drawCircle(cx, cy, min(W, H) * .11, FP("#fff6d0", .12))
    if name in ("city_dusk", "city_day", "forest", "desert", "beach", "snow"):
        sx, sy = (W * .78, hy * .35) if W > H else (W * .72, hy * .25)
        cv.drawCircle(sx, sy, min(W, H) * .16, FP("#fff3c2", .35))
        cv.drawCircle(sx, sy, min(W, H) * .09, FP("#fff3c2", .9))
    if name in ("city_day", "forest", "snow", "beach", "desert"):
        for i in range(5):
            cx, cy = rnd.random() * W, hy * rnd.uniform(.12, .55)
            for dx, dy, r in ((0, 0, 50), (46, 10, 40), (-46, 12, 38), (18, -20, 40)):
                cv.drawCircle(cx + dx, cy + dy, r, FP("#ffffff", .75))
    if deco == "city":
        x = -20
        night = name in ("city_dusk", "city_night")
        while x < W + 20:
            bw = rnd.uniform(90, 180)
            bh = rnd.uniform(.18, .5) * hy * (1 if W > H else .9)
            shade = "#241a36" if night else "#7a8aa8"
            rrect(cv, x, hy - bh, bw, bh + 10, 4, shade, OL, 4)
            for wy in range(int(hy - bh + 20), int(hy - 18), 38):
                for wx in range(int(x + 14), int(x + bw - 22), 30):
                    on = rnd.random() < (.35 if night else .5)
                    cv.drawRect(skia.Rect(wx, wy, wx + 14, wy + 20),
                                FP("#ffd36a" if (on and night) else ("#bfe6f2" if on else "#1a1410"), .9 if on else .25))
            x += bw + rnd.uniform(-10, 20)
    elif deco == "trees":
        for layer in range(2):
            x = -30
            while x < W + 30:
                th = rnd.uniform(.2, .45) * hy * (1.2 if layer == 0 else .9)
                c = ("#0c1c18" if name == "night" else "#2f6a34") if layer == 0 else ("#143024" if name == "night" else "#3c8a42")
                dp(cv, f"M{x} {hy}L{x+60} {hy-th}L{x+120} {hy}z", c, OL, 4)
                dp(cv, f"M{x+14} {hy-th*.4}L{x+60} {hy-th*1.05}L{x+106} {hy-th*.4}z", c, OL, 4)
                x += rnd.uniform(70, 130)
    elif deco == "dunes":
        dp(cv, f"M0 {hy}Q{W*.25} {hy-120} {W*.5} {hy-20}T{W} {hy-60}V{hy+4}H0z", "#e8be78", OL, 5)
        for cx in (W * .12, W * .86):
            dp(cv, f"M{cx} {hy+10}V{hy-110}M{cx} {hy-60}H{cx-34}V{hy-96}M{cx} {hy-40}H{cx+34}V{hy-80}", None, "#2f7a3a", 16)
    elif deco == "sea":
        dp(cv, f"M0 {hy-40}Q{W*.2} {hy-60} {W*.4} {hy-40}T{W*.8} {hy-40}T{W*1.2} {hy-40}V{hy+4}H0z", "#2a82c8", OL, 5)
        px = W * .86
        dp(cv, f"M{px} {hy+30}Q{px+20} {hy-160} {px-10} {hy-300}", None, "#8a5a2a", 18)
        for a in (-1.2, -.5, .3, 1.0, 1.6):
            dp(cv, f"M{px-10} {hy-300}Q{px-10+90*math.cos(a)} {hy-340+60*math.sin(a)} {px-10+150*math.cos(a)} {hy-290+90*abs(math.sin(a))}", None, "#2f9a4a", 14)
    elif deco == "mount":
        for mx, mh in ((W * .2, .7), (W * .55, .95), (W * .88, .6)):
            dp(cv, f"M{mx-260} {hy}L{mx} {hy-hy*mh*.8}L{mx+260} {hy}z", "#6a88b0", OL, 5)
            dp(cv, f"M{mx-60} {hy-hy*mh*.8+86}L{mx} {hy-hy*mh*.8}L{mx+60} {hy-hy*mh*.8+86}Q{mx+20} {hy-hy*mh*.8+60} {mx} {hy-hy*mh*.8+90}Q{mx-30} {hy-hy*mh*.8+60} {mx-60} {hy-hy*mh*.8+86}z", "#ffffff", OL, 4)
    elif deco == "space":
        pc = (W * .22, hy * .55) if W > H else (W * .25, hy * .6)
        cv.drawCircle(pc[0], pc[1], min(W, H) * .12, FP("#d9603a"))
        cv.drawCircle(pc[0], pc[1], min(W, H) * .12, SP(OL, 5))
        dp(cv, f"M{pc[0]-min(W,H)*.2} {pc[1]+20}Q{pc[0]} {pc[1]+70} {pc[0]+min(W,H)*.2} {pc[1]-20}", None, "#f0c070", 8)
    elif deco in ("blocks", "garages"):
        x = -30
        cols = ["#9aa0ac", "#b08070", "#8a98ac", "#c0a090"]
        while x < W + 30:
            bw = rnd.uniform(200, 320)
            bh = rnd.uniform(.35, .6) * hy
            rrect(cv, x, hy - bh, bw, bh + 10, 4, cols[rnd.randrange(4)], OL, 3)
            for wy in range(int(hy - bh + 22), int(hy - 70), 52):
                for wx in range(int(x + 18), int(x + bw - 34), 44):
                    rrect(cv, wx, wy, 26, 34, 3, "#d6ecf8" if rnd.random() < .7 else "#ffe9a8", OL, 2)
            x += bw + rnd.uniform(-20, 10)
        if deco == "garages":
            gx, n = -20, 17
            cols2 = ["#4a6a4a", "#4a5a7a", "#7a4a3a", "#6a6a4a"]
            gw = 220 if W > H else 190
            while gx < W + 40:
                rrect(cv, gx, hy - 150, gw, 160, 4, cols2[n % 4], OL, 4)
                for ly in range(int(hy - 130), int(hy - 10), 22):
                    dp(cv, f"M{gx+8} {ly}H{gx+gw-8}", None, "#000000", 2, .25)
                text(cv, str(n), gx + gw / 2, hy - 160, 34, "#ffffff", OL, 5)
                gx += gw + 14
                n += 1
    if deco in ("classroom", "darkroom", "corridor"):
        cv.drawRect(skia.Rect(0, 0, W, hy), skia.Paint(Shader=lingrad(0, 0, 0, hy, [(0, top, 1), (1, bot, 1)])))
        cv.drawRect(skia.Rect(0, hy - 14, W, hy + 4), FP("#3a2a1a"))
        if deco == "classroom":
            bx, bw = (W * .08, W * .5) if W > H else (W * .08, W * .84)
            rrect(cv, bx, hy * .14, bw, hy * .5, 8, "#2f4a3a", "#8a6a38", 10)
            dp(cv, f"M{bx+40} {hy*.3}H{bx+bw*.5}M{bx+40} {hy*.4}H{bx+bw*.7}", None, "#ffffff", 5, .6)
            if W > H:
                rrect(cv, W * .68, hy * .12, W * .24, hy * .42, 8, "#9ad8ff", OL, 8)
        elif deco == "darkroom":
            ww = min(W, H) * .34
            wx, wy = (W * .6, hy * .12) if W > H else (W * .5, hy * .1)
            rrect(cv, wx, wy, ww, ww * 1.1, 10, "#1c2a5a", OL, 8)
            cv.drawCircle(wx + ww * .65, wy + ww * .35, ww * .16, FP("#fff6d0"))
            dp(cv, f"M{wx+ww/2} {wy}V{wy+ww*1.1}M{wx} {wy+ww*.55}H{wx+ww}", None, OL, 6)
            rrect(cv, W * .04, hy * .55, W * .34, hy * .45, 14, "#2a2a4a", OL, 5)
        else:
            n = 3 if W > H else 2
            for i in range(n):
                dx = W * (.15 + .3 * i) if W > H else W * (.12 + .46 * i)
                rrect(cv, dx, hy * .22, W * .12 if W > H else W * .3, hy * .78, 6, "#3a4a4a", OL, 5)
                cv.drawCircle(dx + (W * .1 if W > H else W * .25), hy * .62, 8, FP("#d9b04a"))
            rrect(cv, W * .45, 0, W * .1, 28, 6, "#ffe9a8", OL, 4)
    # ground
    if deco in ("room", "lab"):
        cv.drawRect(skia.Rect(0, 0, W, hy), skia.Paint(Shader=lingrad(0, 0, 0, hy, [(0, top, 1), (1, bot, 1)])))
        cv.drawRect(skia.Rect(0, hy - 14, W, hy + 4), FP("#5a3a1e" if deco == "room" else "#46555e"))
        ww = min(W, H) * .42
        wx, wy = (W * .64, hy * .12) if W > H else (W * .52, hy * .1)
        rrect(cv, wx, wy, ww, ww * .8, 10, "#9ad8ff" if deco == "room" else "#c8f0f0", OL, 8)
        dp(cv, f"M{wx+ww/2} {wy}V{wy+ww*.8}M{wx} {wy+ww*.4}H{wx+ww}", None, OL, 6)
        if deco == "room":
            rrect(cv, W * .06, hy * .3, W * .26 if W > H else W * .4, hy * .06, 6, "#8a5a30", OL, 5)
            for i, c in enumerate(("#c0392b", "#2a82c8", "#f2c14e", "#3a9a5a")):
                rrect(cv, W * .08 + i * 46, hy * .3 - 80, 34, 80, 5, c, OL, 4)
        else:
            for i in range(4):
                bx = W * .05 + i * 70
                dp(cv, f"M{bx+20} {hy*.4}V{hy*.5}L{bx} {hy*.62}H{bx+40}L{bx+20} {hy*.5}", ("#7ad0e8", "#f2a0c0", "#a8e060", "#f2c14e")[i], OL, 4)
    gp = skia.Paint(Shader=lingrad(0, hy, 0, H, [(0, g1, 1), (1, g2, 1)]))
    cv.drawRect(skia.Rect(0, hy, W, H), gp)
    cv.drawRect(skia.Rect(0, hy - 3, W, hy + 3), FP(OL))
    if deco in ("room", "lab", "classroom", "darkroom", "corridor"):
        for i in range(0, int(W), 200):
            dp(cv, f"M{i} {hy}L{i-120} {H}", None, OL, 3, .25)
    elif name in ("city_day", "city_dusk"):
        dp(cv, f"M0 {hy+(H-hy)*.55}H{W}", None, "#e8e0c0", 6, .8)


class Scenery:
    """Кэш статичных фонов (рисуются 1 раз в увеличенном разрешении)."""

    def __init__(self, W, H, hz, k=2.0):
        self.W, self.H, self.hz, self.k = W, H, hz, k
        self.cache = {}

    def get(self, name):
        name = theme_of(name)
        if name not in self.cache:
            if len(self.cache) > 2:
                self.cache.pop(next(iter(self.cache)))
            s = skia.Surface(int(self.W * self.k), int(self.H * self.k))
            cv = s.getCanvas()
            cv.scale(self.k, self.k)
            draw_static_bg(cv, name, self.W, self.H, self.hz)
            self.cache[name] = s.makeImageSnapshot()
        return name, self.cache[name]


def draw_particles(cv, name, W, H, t, hz):
    rnd = random.Random(5)
    n = 26
    for i in range(n):
        bx, by, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(.3, 1)
        if name in ("snow",):
            x = (bx + 40 * math.sin(t * sp + i)) % W
            y = (by + t * 90 * sp) % H
            cv.drawCircle(x, y, 4 + 3 * sp, FP("#ffffff", .9))
        elif name in ("night", "forest"):
            x = bx + 60 * math.sin(t * .6 * sp + i)
            y = H * hz * .6 + by * .3 + 30 * math.cos(t * .8 * sp + i * 2)
            a = .35 + .65 * abs(math.sin(t * 2 * sp + i))
            cv.drawCircle(x, y, 5, FP("#fff59a", a * .4))
            cv.drawCircle(x, y, 2.5, FP("#fff59a", a))
        elif name in ("space", ):
            a = .3 + .7 * abs(math.sin(t * 2 * sp + i))
            cv.drawCircle(bx, by * hz, 2.5, FP("#ffffff", a))
        else:
            x = (bx + t * 30 * sp) % W
            y = (by + 25 * math.sin(t * .5 + i)) % H
            cv.drawCircle(x, y, 3, FP("#ffffff", .22))


_vig = {}


def draw_vignette(cv, W, H):
    key = (W, H)
    if key not in _vig:
        sh = skia.GradientShader.MakeRadial((W / 2, H / 2), max(W, H) * .72,
                                            [C("#000000", 0), C("#000000", 0), C("#000000", .55)], [0, .55, 1])
        _vig[key] = skia.Paint(Shader=sh)
    cv.drawRect(skia.Rect(0, 0, W, H), _vig[key])

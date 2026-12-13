"""Оркестратор: тема -> сценарий -> озвучка -> звук -> рендер -> загрузка на YouTube."""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import render, script_gen as G, sfx, tts

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
HIST = ROOT / "data" / "history.json"
FONT = ROOT / "assets" / "RussoOne-Regular.ttf"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/russoone/RussoOne-Regular.ttf"

CFG = {
    "short": dict(size=(1080, 1920), fps=30, rate=8, gap=.14, lead=.05, linegap=.12, tail=.9, lo=33, hi=48, target=41, bpm=118),
    "long": dict(size=(1920, 1080), fps=24, rate=0, gap=.5, lead=.15, linegap=.25, tail=1.5, lo=500, hi=585, target=540, bpm=100),
}


def ensure_font():
    FONT.parent.mkdir(exist_ok=True)
    if not FONT.exists():
        try:
            urllib.request.urlretrieve(FONT_URL, FONT)
        except Exception as e:
            print("Шрифт не скачался:", e)
    if FONT.exists() and FONT.stat().st_size > 10000:
        return str(FONT)
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",):
        if os.path.exists(p):
            return p
    raise RuntimeError("Нет шрифта с кириллицей")


def load_hist():
    try:
        return json.loads(HIST.read_text("utf-8"))
    except Exception:
        return []


def fake_script(kind, genre):
    chars = G.norm_chars([
        {"id": "egor", "name": "Егор", "gender": "m", "hair": "short", "hair_color": "#3a2a1a", "top": "#8a8fa0", "bottom": "#3a3f55", "acc": "backpack", "zip": True},
        {"id": "lena", "name": "Лена", "gender": "f", "hair": "long", "hair_color": "#d8b04a", "top": "#f090b0", "bottom": "#c06080"},
        {"id": "tom", "name": "Тень", "gender": "m", "type": "shadow"}])
    n = 7 if kind == "short" else 14
    scenes = []
    for i in range(n):
        sc = {"title": f"Глава {i+1}", "kind": "story", "bg": G.BGS[i % len(G.BGS)], "mood": ["normal", "creepy", "scare"][i % 3],
              "cast": [{"id": ["egor", "lena", "tom"][(i + k) % 3], "emo": G.EMOS[(i * 3 + k) % 8], "act": G.ACTS[(i + k) % 6]} for k in range(2 + i % 2)],
              "prop": G.PROPS[i % 6], "sticker": "НЕОЖИДАННО" if i % 2 else "", "sfx": G.SFXS[i % 7],
              "lines": [{"who": "narrator", "text": "Это проверочный текст рассказчика для самопроверки конвейера."},
                        {"who": "egor", "text": "А это реплика героя, которая тоже просто заполняет время!"},
                        {"who": "lena", "text": "Ничего себе, как всё складно получилось."}]}
        scenes.append(G.norm_scene(sc, i, chars))
    return {"title": "Самопроверка конвейера", "description": "Тестовый выпуск.", "tags": ["тест"]}, chars, scenes


def fake_synth(text, voice, rate, path, pitch="+0Hz"):
    dur = max(1.2, len(text.split()) * 0.36)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=180:duration={dur}",
                    "-c:a", "libmp3lame", path], check=True)
    return dur, tts.align(text, [], dur)


MALE_P = [22, -14, 34, -24, 12, 40]
FEMALE_P = [0, 14, -10, 24, 8]


def voice_map(chars):
    """Разные голоса: мужской/женский + свой сдвиг тона у каждого героя."""
    narr = os.environ.get("TTS_VOICE") or "ru-RU-DmitryNeural"
    vm = {"narrator": (narr, "+0Hz")}
    mi = fi = 0
    for cid, c in chars.items():
        if c["gender"] == "f" or c["type"] == "ghost":
            vm[cid] = ("ru-RU-SvetlanaNeural", f"{FEMALE_P[fi % len(FEMALE_P)]:+d}Hz")
            fi += 1
        else:
            off = MALE_P[mi % len(MALE_P)] - (50 if c["type"] in ("shadow", "zombie", "blob", "robot") else 0)
            vm[cid] = ("ru-RU-DmitryNeural", f"{off:+d}Hz")
            mi += 1
    return vm


def synth_all(scenes, vm, rate, adir, selftest, c):
    fn = fake_synth if selftest else tts.synth
    for i, s in enumerate(scenes):
        t = c["lead"]
        s["clips"] = []
        for j, ln in enumerate(s["lines"]):
            p = str(adir / f"s{i:02d}_{j:02d}.mp3")
            voice, pitch = vm.get(ln["who"], vm["narrator"])
            dur, words = fn(ln["text"], voice, f"{rate:+d}%", p, pitch)
            s["clips"].append({"file": p, "t": t, "dur": dur, "who": ln["who"], "words": words})
            t += dur + c["linegap"]
        s["adur"] = t - c["lead"] - c["linegap"]


def total_len(scenes, c):
    return sum(c["lead"] + s["adur"] + c["gap"] for s in scenes) + c["tail"]


def build_plan(scenes, c, kind, font, audio_wav, chars, genre):
    t = 0.0
    out = []
    for i, s in enumerate(scenes):
        end = t + c["lead"] + s["adur"] + c["gap"] + (c["tail"] if i == len(scenes) - 1 else 0)
        d = {k: v for k, v in s.items()}
        words = []
        for cl in s["clips"]:
            for w in cl["words"]:
                words.append({"w": w["w"], "s": t + cl["t"] + w["s"], "e": t + cl["t"] + w["e"], "spk": cl["who"]})
        d.update(idx=i, start=t, end=end, words=words)
        out.append(d)
        t = end
    return {"scenes": out, "duration": t, "font": font, "kind": kind, "audio": audio_wav, "chars": chars, "genre": genre}


def fmt_ts(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["short", "long"], required=True)
    ap.add_argument("--genre", choices=G.GENRES, default=None)
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--selftest", action="store_true", help="без LLM и edge-tts: проверка рендера")
    args = ap.parse_args()
    kind, c = args.kind, CFG[args.kind]
    t0 = time.time()
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "audio").mkdir(parents=True)
    (OUT / "tmp").mkdir()
    font = ensure_font()
    hist = load_hist()

    print("== 1. Сценарий")
    genre = args.genre or os.environ.get("GENRE") or random.choice(G.GENRES)
    print("Жанр:", genre)
    if args.selftest:
        meta, chars, scenes = fake_script(kind, genre)
    elif kind == "short":
        meta, chars, scenes = G.gen_short(hist, genre)
    else:
        meta, chars, scenes = G.gen_long(hist, genre)
    print("Тема:", meta["title"])
    print(f"Героев: {len(chars)}, сцен: {len(scenes)}, слов: {sum(G.scene_words(x) for x in scenes)}")

    print("== 2. Озвучка")
    vm = voice_map(chars)
    rate = c["rate"]
    for attempt in range(3):
        synth_all(scenes, vm, rate, OUT / "audio", args.selftest, c)
        total = total_len(scenes, c)
        print(f"  длительность {total:.1f} c при скорости {rate:+d}%")
        if c["lo"] <= total <= c["hi"] or args.selftest:
            break
        new = int(round(((1 + rate / 100) * total / c["target"] - 1) * 100))
        new = max(-25, min(40, new))
        if new == rate:
            break
        rate = new
    if kind == "short":
        while total_len(scenes, c) > 49.5 and len(scenes) > 4:
            scenes.pop(len(scenes) // 2)
        total = total_len(scenes, c)
        if total < 30.5:
            c = dict(c, tail=c["tail"] + min(5, 31 - total))
    audio_wav = str(OUT / "mix.wav")
    plan = build_plan(scenes, c, kind, font, audio_wav, chars, genre)
    print(f"Итоговая длительность: {plan['duration']:.1f} c")

    print("== 3. Звук")
    sfx.build_audio(plan["scenes"], plan["duration"], audio_wav, c["bpm"], dark=(genre == "horror"))

    print("== 4. Рендер")
    ow, oh = c["size"]
    video = str(OUT / "video.mp4")
    render.render_video(plan, kind, video, str(OUT / "tmp"), ow, oh, c["fps"])
    thumb = None
    if kind == "long":
        thumb = str(OUT / "thumb.jpg")
        try:
            render.render_thumbnail(plan, kind, thumb, meta["title"])
        except Exception as e:
            print("Обложка не создана:", e)
            thumb = None
    chapters = ""
    if kind == "long":
        chapters = "\n\nТаймкоды:\n" + "\n".join(f"{fmt_ts(s['start'])} {s['title'] or 'Глава'}" for s in plan["scenes"])
    tags = meta["tags"]
    HT = {"funny": "#истории #юмор #мультик", "whatif": "#чтоесли #юмор #мультик", "horror": "#хоррор #страшилка #мультик"}[genre]
    if kind == "short":
        desc = f"{meta['description']}\n\n#shorts {HT}"
        tags = list(dict.fromkeys(["shorts"] + tags))
        title = meta["title"]
    else:
        desc = f"{meta['description']}{chapters}\n\n{HT}"
        title = meta["title"]
    (OUT / "script.json").write_text(json.dumps({"meta": meta, "desc": desc, "scenes": [
        {k: v for k, v in s.items() if k not in ("words", "clips")} for s in plan["scenes"]], "chars": chars},
        ensure_ascii=False, indent=1), "utf-8")
    print(f"Рендер готов за {(time.time() - t0) / 60:.1f} мин: {video}")

    if args.no_upload or args.selftest:
        print("Загрузка пропущена.")
        return
    print("== 5. Загрузка на YouTube")
    from . import uploader
    vid = uploader.upload(video, title, desc, tags, publish_at=os.environ.get("PUBLISH_AT") or None,
                          privacy=os.environ.get("YT_PRIVACY") or "public", thumbnail=thumb)
    hist.append({"title": meta["title"], "kind": kind, "genre": genre, "video_id": vid,
                 "date": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
    HIST.parent.mkdir(exist_ok=True)
    HIST.write_text(json.dumps(hist[-300:], ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()

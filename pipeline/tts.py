"""Озвучка edge-tts + тайминги слов для субтитров."""
import asyncio
import json
import subprocess
import time

import edge_tts


def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


async def _one(text, voice, rate, path, pitch="+0Hz"):
    try:
        com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    except TypeError:  # старые версии edge-tts без параметра boundary
        com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    events = []
    got_audio = False
    with open(path, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
                got_audio = True
            elif ch["type"] in ("WordBoundary", "SentenceBoundary"):
                events.append(ch)
    if not got_audio:
        raise RuntimeError("edge-tts не вернул аудио")
    return events


def align(text, events, total):
    """Раскладывает слова текста по времени. Возвращает [{w,s,e}]."""
    tokens = text.split()
    if not tokens:
        return []
    words = [e for e in events if e["type"] == "WordBoundary"]
    if words and len(words) == len(tokens):
        out = []
        for tok, e in zip(tokens, words):
            s = e["offset"] / 1e7
            out.append({"w": tok, "s": s, "e": s + e["duration"] / 1e7})
        return out
    if words:
        t0 = words[0]["offset"] / 1e7
        t1 = (words[-1]["offset"] + words[-1]["duration"]) / 1e7
    else:
        t0, t1 = 0.05, max(total - 0.1, 0.5)
    weights = [len(t) + 1.5 for t in tokens]
    for i, t in enumerate(tokens):  # пауза после знаков препинания
        if t[-1:] in ".!?…":
            weights[i] += 3
        elif t[-1:] in ",;:—":
            weights[i] += 1.5
    sw = sum(weights)
    out, cur = [], t0
    for tok, w in zip(tokens, weights):
        d = (t1 - t0) * w / sw
        out.append({"w": tok, "s": cur, "e": cur + d * .92})
        cur += d
    return out


def synth(text, voice, rate, path, pitch="+0Hz", tries=5):
    last = None
    for k in range(tries):
        try:
            events = asyncio.run(_one(text, voice, rate, path, pitch))
            dur = probe_duration(path)
            return dur, align(text, events, dur)
        except Exception as e:  # сеть / сервис
            last = e
            print(f"  edge-tts попытка {k+1} не удалась: {e}")
            time.sleep(2 + 3 * k)
    raise RuntimeError(f"edge-tts не сработал: {last}")
